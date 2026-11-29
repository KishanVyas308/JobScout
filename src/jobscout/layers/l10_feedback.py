"""L10 — local feedback loop. Your skips, saves and applications nudge scores; nothing leaves the machine.

Design rules (so it stays honest and reversible):
  * a signal needs at least 3 skips (2 for positives) before it moves anything, so one mis-click changes nothing;
  * each nudge is small and shown as its own line in the score breakdown, with the count behind it;
  * total effect is capped (-10 .. +8) and never touches hard filters or the component weights;
  * changes to your hard filters (pay floor, cities, bond limit) are only SUGGESTED, with the exact edit;
  * `jobscout feedback reset` forgets everything learned so far; config `feedback.enabled: false` turns it off.
"""
from __future__ import annotations

import json
import sqlite3
import statistics
from collections import Counter

MIN_NEG, MIN_POS = 3, 2
CAP_NEG, CAP_POS = -10, 8
ACTIVE_STATUSES = ("saved", "applied", "referred", "interviewing", "offer")


def reset_at(conn: sqlite3.Connection) -> str:
    r = conn.execute("SELECT value FROM meta WHERE key='feedback_reset_at'").fetchone()
    return r["value"] if r else ""


def reset(conn: sqlite3.Connection, now_iso: str) -> None:
    conn.execute("INSERT INTO meta(key,value) VALUES('feedback_reset_at',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now_iso,))
    conn.commit()


def _norm(conn, fp: str) -> dict | None:
    r = conn.execute("SELECT data FROM jobs WHERE fingerprint=?", (fp,)).fetchone()
    return json.loads(r["data"]) if r else None


def learn(conn: sqlite3.Connection, profile: dict) -> dict:
    since = reset_at(conn)
    mine = {s["name"] for s in profile.get("skills", [])} | set((profile.get("switcher") or {}).get("skills_depth", {}))
    neg = {k: Counter() for k in ("company_type", "role_family", "city", "skill")}
    pos = {k: Counter() for k in neg}
    reasons: Counter = Counter()
    skipped: list[dict] = []
    for a in conn.execute("SELECT fingerprint,reason,at FROM actions WHERE kind='skip' AND at>?", (since,)):
        n = _norm(conn, a["fingerprint"])
        if not n:
            continue
        reasons[a["reason"]] += 1
        skipped.append({"reason": a["reason"], "norm": n})
        if a["reason"] == "service_company":
            neg["company_type"][n["company_type"] if n["company_type"] != "unknown" else "service"] += 1
        elif a["reason"] == "wrong_city":
            for c in n["cities"]:
                neg["city"][c] += 1
        elif a["reason"] == "wrong_stack":
            neg["role_family"][n["role_family"]] += 1
            for s in n["skills"]:
                if s not in mine:
                    neg["skill"][s] += 1
    for a in conn.execute("SELECT fingerprint FROM applications WHERE status IN (%s) AND updated_at>?" % ",".join("?" * len(ACTIVE_STATUSES)),
                          (*ACTIVE_STATUSES, since)):
        n = _norm(conn, a["fingerprint"])
        if not n:
            continue
        pos["role_family"][n["role_family"]] += 1
        pos["company_type"][n["company_type"]] += 1
        for c in n["cities"]:
            pos["city"][c] += 1
        for s in n["skills"]:
            pos["skill"][s] += 1
    return {"neg": neg, "pos": pos, "reasons": reasons, "skipped": skipped,
            "signals": sum(reasons.values()) + sum(pos["role_family"].values())}


def adjust(norm: dict, fb: dict | None) -> list[dict]:
    """Small, explained nudges for one job. Empty list when there is not enough evidence."""
    if not fb:
        return []
    adj: list[dict] = []
    neg, pos = fb["neg"], fb["pos"]

    def add(points: int, reason: str) -> None:
        if points:
            adj.append({"label": "feedback", "points": points, "reason": reason})

    ct, rf = norm["company_type"], norm["role_family"]
    if neg["company_type"][ct] >= MIN_NEG:
        n = neg["company_type"][ct]
        add(-min(4, n - 1), f"you skipped {n} '{ct}' company roles as a poor fit")
    if neg["role_family"][rf] >= MIN_NEG:
        n = neg["role_family"][rf]
        add(-min(4, n - 1), f"you skipped {n} '{rf}' roles for the wrong stack")
    cities = norm["cities"]
    if cities and all(neg["city"][c] >= MIN_NEG for c in cities):
        n = min(neg["city"][c] for c in cities)
        add(-min(4, n - 1), f"you skipped {n}+ roles in {', '.join(cities)} as the wrong city")
    flagged = [s for s in norm["skills"] if neg["skill"][s] >= MIN_NEG]
    if flagged:
        add(-2, "stack you skipped before: " + ", ".join(flagged[:3]))
    if pos["role_family"][rf] >= MIN_POS:
        n = pos["role_family"][rf]
        add(min(3, n - 1), f"you saved or applied to {n} '{rf}' roles")
    if pos["company_type"][ct] >= MIN_POS and ct != "unknown":
        n = pos["company_type"][ct]
        add(min(2, n - 1), f"you saved or applied to {n} '{ct}' company roles")
    liked = [s for s in norm["skills"] if pos["skill"][s] >= 3]
    if liked:
        add(2, "stack you applied to before: " + ", ".join(liked[:3]))
    total = sum(a["points"] for a in adj)
    if total < CAP_NEG or total > CAP_POS:
        capped = max(CAP_NEG, min(CAP_POS, total))
        adj.append({"label": "cap", "points": capped - total, "reason": f"total feedback effect capped at {CAP_NEG}..+{CAP_POS}"})
    return adj


def _median_pay(skipped: list[dict]) -> tuple[str, int, int] | None:
    st = [s["norm"]["stipend"]["monthly_max"] for s in skipped if s["norm"].get("stipend")]
    ctc = [s["norm"]["ctc"]["annual_max"] for s in skipped if s["norm"].get("ctc")]
    if len(st) >= len(ctc) and st:
        return "stipend", int(statistics.median(st)), len(st)
    if ctc:
        return "ctc", int(statistics.median(ctc)), len(ctc)
    return None


def suggestions(fb: dict, profile: dict) -> list[dict]:
    """Edits to your hard filters that the evidence points to. Never applied automatically."""
    out: list[dict] = []
    skipped = fb["skipped"]
    by = lambda r: [s for s in skipped if s["reason"] == r]
    low = by("low_pay")
    if len(low) >= MIN_NEG and (m := _median_pay(low)):
        kind, val, n = m
        key = "pay.min_stipend_monthly" if kind == "stipend" else "pay.min_ctc_annual"
        cur = profile["pay"].get("min_stipend_monthly" if kind == "stipend" else "min_ctc_annual")
        if cur is None or val > cur:
            out.append({"kind": "low_pay", "edit": {"path": key, "from": cur, "to": val + 1},
                        "message": f"You skipped {len(low)} roles for low pay (median stated {kind} ₹{val:,}, from {n} with pay stated). "
                                   f"Consider setting {key} above ₹{val:,}."})
    bonds = by("bond")
    if len(bonds) >= 2 and (profile["bond"].get("max_months") or 0) > 0:
        out.append({"kind": "bond", "edit": {"path": "bond.max_months", "from": profile["bond"]["max_months"], "to": 0},
                    "message": f"You skipped {len(bonds)} roles for a bond but accept up to {profile['bond']['max_months']} months. Consider 0."})
    for c, n in fb["neg"]["city"].items():
        if n >= MIN_NEG and c in profile["location"].get("accepted_cities", []):
            out.append({"kind": "wrong_city", "edit": {"path": "location.accepted_cities", "remove": c},
                        "message": f"You skipped {n} roles in {c} as the wrong city but it is in your accepted cities. Consider removing it."})
    for t, n in fb["neg"]["company_type"].items():
        if n >= MIN_NEG and t in profile.get("company_types", []):
            out.append({"kind": "service_company", "edit": {"path": "company_types", "remove": t},
                        "message": f"You skipped {n} '{t}' roles but list it as a preferred company type. Consider removing it."})
    for f, n in fb["neg"]["role_family"].items():
        if n >= MIN_NEG and f in profile["targets"]["role_families"]:
            out.append({"kind": "wrong_stack", "edit": {"path": "targets.role_families", "remove": f},
                        "message": f"You skipped {n} '{f}' roles for the wrong stack but it is a target family. Consider removing it."})
    return out


def summary(fb: dict) -> dict:
    top = lambda c: [(k, n) for k, n in c.most_common(5) if n]
    return {"skip_reasons": dict(fb["reasons"]),
            "learned_against": {k: top(v) for k, v in fb["neg"].items() if v},
            "learned_toward": {k: top(v) for k, v in fb["pos"].items() if v},
            "thresholds": {"skips_needed": MIN_NEG, "positives_needed": MIN_POS, "cap": [CAP_NEG, CAP_POS]}}
