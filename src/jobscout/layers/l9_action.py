"""L9 — Today list, tracker and memory rules. Nothing here ever contacts anyone."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from ..config import iso, parse_iso
from .. import referrals
from .l6_scoring import explain

ACTIVE = ("applied", "referred", "interviewing", "offer")
PIPELINE = ("saved", "applied", "referred", "interviewing", "offer", "closed")
SKIP_REASONS = ("wrong_city", "service_company", "low_pay", "wrong_stack", "bond", "other")


# ------------------------------------------------------------------ id resolution
def resolve(conn: sqlite3.Connection, prefix: str) -> str:
    rows = conn.execute("SELECT fingerprint FROM jobs WHERE fingerprint LIKE ?", (prefix.lower() + "%",)).fetchall()
    if not rows:
        raise ValueError(f"no lead matches id {prefix!r}")
    if len(rows) > 1:
        raise ValueError(f"id {prefix!r} is ambiguous; use more characters")
    return rows[0]["fingerprint"]


# ------------------------------------------------------------------ actions
def set_status(conn, fp: str, status: str, now: datetime, cfg: dict, notes: str = "", applied_at: datetime | None = None) -> dict:
    if status not in PIPELINE:
        raise ValueError(f"status must be one of {', '.join(PIPELINE)}")
    job = conn.execute("SELECT company_id FROM jobs WHERE fingerprint=?", (fp,)).fetchone()
    cur = conn.execute("SELECT * FROM applications WHERE fingerprint=?", (fp,)).fetchone()
    applied_at_param = applied_at
    applied_at = cur["applied_at"] if cur else None
    follow = cur["followup_at"] if cur else None
    if status in ACTIVE and not applied_at:
        when = applied_at_param or now
        applied_at = iso(when)
        follow = iso(when + timedelta(days=cfg["suppression"]["followup_days"]))
    if status in ("interviewing", "offer", "closed"):
        follow = None
    conn.execute(
        "INSERT INTO applications(fingerprint,company_id,status,applied_at,followup_at,notes,updated_at) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(fingerprint) DO UPDATE SET status=excluded.status, applied_at=excluded.applied_at, "
        "followup_at=excluded.followup_at, notes=CASE WHEN excluded.notes!='' THEN excluded.notes ELSE notes END, "
        "updated_at=excluded.updated_at",
        (fp, job["company_id"], status, applied_at, follow, notes, iso(now)))
    conn.commit()
    return {"fingerprint": fp, "status": status, "followup_at": follow}


def skip(conn, fp: str, reason: str, now: datetime) -> None:
    if reason not in SKIP_REASONS:
        raise ValueError(f"reason must be one of {', '.join(SKIP_REASONS)}")
    conn.execute("INSERT INTO actions(fingerprint,kind,reason,at) VALUES(?,?,?,?)", (fp, "skip", reason, iso(now)))
    conn.commit()


def snooze(conn, fp: str, days: int, now: datetime) -> str:
    until = iso(now + timedelta(days=days))
    conn.execute("INSERT INTO actions(fingerprint,kind,until,at) VALUES(?,?,?,?)", (fp, "snooze", until, iso(now)))
    conn.commit()
    return until


# ------------------------------------------------------------------ suppression
def suppression(conn, job: sqlite3.Row, score: int, cfg: dict, now: datetime) -> tuple[bool, str, str | None]:
    """(hidden, reason, note). `note` is set when a strong different role at an applied company is still shown."""
    fp = job["fingerprint"]
    sup = cfg["suppression"]
    app = conn.execute("SELECT status FROM applications WHERE fingerprint=?", (fp,)).fetchone()
    if app:
        return True, f"in your tracker ({app['status']})", None
    if conn.execute("SELECT 1 FROM actions WHERE fingerprint=? AND kind='skip'", (fp,)).fetchone():
        return True, "skipped", None
    sn = conn.execute("SELECT until FROM actions WHERE fingerprint=? AND kind='snooze' ORDER BY id DESC LIMIT 1", (fp,)).fetchone()
    if sn and parse_iso(sn["until"]) > now:
        return True, f"snoozed until {sn['until'][:10]}", None

    mode = sup["applied_company_mode"]
    if mode != "role":
        placeholders = ",".join("?" * len(ACTIVE))
        ap = conn.execute(f"SELECT applied_at FROM applications WHERE company_id=? AND status IN ({placeholders}) "
                          "ORDER BY applied_at DESC LIMIT 1", (job["company_id"], *ACTIVE)).fetchone()
        if ap and ap["applied_at"]:
            age = (now - parse_iso(ap["applied_at"])).days
            if mode == "forever":
                return True, "you applied to this company (hidden forever)", None
            if age < sup["applied_company_days"]:
                if score >= cfg["scoring"]["strong_score"]:
                    return False, "", f"You applied to this company {age} days ago; this is a different, strong role."
                return True, f"you applied to this company {age} days ago", None
    return False, "", None


def _components(br: dict) -> list[dict]:
    out = []
    for name, c in br["components"].items():
        pct = c["points"] / c["weight"] if c["weight"] else 0
        out.append({"name": name.replace("_", " "), "points": c["points"], "weight": c["weight"],
                    "reason": c["reason"], "bucket": int(round(max(0, min(1, pct)) * 20)) * 5})
    return out


def readiness(norm: dict, br: dict) -> int | None:
    """Share of the listed skills you already have (growth skills do not count). None when the posting lists none."""
    total = len(norm["skills"])
    if not total:
        return None
    have = sum(1 for m in br["matched_skills"] if "grow into" not in m)
    return round(100 * have / total)


# ------------------------------------------------------------------ Today
def _lead_dict(r: sqlite3.Row, norm: dict, ev: sqlite3.Row, note: str | None, reappeared: bool) -> dict:
    br = json.loads(ev["breakdown"])
    return {
        "id": r["fingerprint"][:10], "fingerprint": r["fingerprint"], "title": r["title"], "company": norm["company"],
        "company_type": norm["company_type"], "cities": norm["cities"], "micro_markets": norm["micro_markets"],
        "url": r["url"], "kind": norm.get("kind", "job"), "score": ev["score"],
        "why": explain(br), "matched_skills": br["matched_skills"], "gaps": br["gaps"],
        "warnings": json.loads(ev["warnings"]), "trust": json.loads(ev["trust"]),
        "first_seen": r["first_seen"], "note": note, "reappeared": reappeared,
        "stipend": norm["stipend"], "ctc": norm["ctc"], "via": r["source"], "referrals": [], "readiness": readiness(norm, br),
        "components": _components(br), "adjustments": br.get("adjustments", []),
    }


def today(conn: sqlite3.Connection, cfg: dict, now: datetime, *, limit: int | None = None, mark: bool = True,
          sticky_hours: float = 0) -> list[dict]:
    """sticky_hours keeps leads first shown in the last N hours on the list (the dashboard uses 24 so a refresh
    does not make them vanish); they are not counted as a second showing."""
    limit = limit or cfg["scoring"]["today_limit"]
    rows = conn.execute(
        "SELECT j.*, e.score AS score FROM jobs j JOIN evaluations e USING(fingerprint) "
        "WHERE j.status='open' AND e.passed=1 AND e.score>=? ORDER BY e.score DESC, j.first_seen", (cfg["scoring"]["min_score"],)
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        hidden, _, note = suppression(conn, r, r["score"], cfg, now)
        if hidden:
            continue
        sh = conn.execute("SELECT * FROM shown WHERE fingerprint=?", (r["fingerprint"],)).fetchone()
        reappear = sticky = False
        if sh:
            # shown but ignored: reappears exactly once after N days, then never again
            if sh["count"] == 1 and (now - parse_iso(sh["first_shown"])).total_seconds() < sticky_hours * 3600:
                sticky = True
            elif sh["count"] == 1 and (now - parse_iso(sh["last_shown"])).days >= cfg["suppression"]["reappear_after_days"]:
                reappear = True
            else:
                continue
        ev = conn.execute("SELECT * FROM evaluations WHERE fingerprint=?", (r["fingerprint"],)).fetchone()
        d = _lead_dict(r, json.loads(r["data"]), ev, note, reappear)
        d["sticky"] = sticky
        d["referrals"] = referrals.match(conn, d["company"])
        out.append(d)
        if len(out) >= limit:
            break
    if mark:
        for d in (x for x in out if not x["sticky"]):
            conn.execute("INSERT INTO shown(fingerprint,first_shown,last_shown,count) VALUES(?,?,?,1) "
                         "ON CONFLICT(fingerprint) DO UPDATE SET last_shown=excluded.last_shown, count=count+1",
                         (d["fingerprint"], iso(now), iso(now)))
        conn.commit()
    return out


def excluded(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute("SELECT j.fingerprint, j.title, j.data, e.exclusions FROM jobs j JOIN evaluations e USING(fingerprint) "
                        "WHERE j.status='open' AND e.passed=0 ORDER BY j.first_seen DESC LIMIT ?", (limit,)).fetchall()
    return [{"id": r["fingerprint"][:10], "title": r["title"], "company": json.loads(r["data"])["company"],
             "reasons": [x["message"] for x in json.loads(r["exclusions"])]} for r in rows]


def explain_lead(conn, fp: str) -> dict:
    r = conn.execute("SELECT * FROM jobs WHERE fingerprint=?", (fp,)).fetchone()
    ev = conn.execute("SELECT * FROM evaluations WHERE fingerprint=?", (fp,)).fetchone()
    norm = json.loads(r["data"])
    d = _lead_dict(r, norm, ev, None, False) if ev else {"title": r["title"]}
    d["passed_filters"] = bool(ev["passed"]) if ev else None
    d["exclusions"] = [x["message"] for x in json.loads(ev["exclusions"])] if ev else []
    d["status"] = r["status"]
    d["referrals"] = referrals.match(conn, d.get("company", ""))
    d["events"] = [dict(e) for e in conn.execute("SELECT event, detail, at FROM job_events WHERE fingerprint=? ORDER BY id", (fp,))]
    return d


# ------------------------------------------------------------------ tracker
def tracker(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    rows = conn.execute(
        "SELECT a.*, j.title, j.status AS job_status, j.data FROM applications a JOIN jobs j USING(fingerprint) "
        "ORDER BY a.updated_at DESC").fetchall()
    return [{"id": r["fingerprint"][:10], "title": r["title"], "company": json.loads(r["data"])["company"],
             "status": r["status"], "applied_at": r["applied_at"], "followup_at": r["followup_at"],
             "posting": r["job_status"],
             "followup_due": bool(r["followup_at"] and parse_iso(r["followup_at"]) <= now and r["status"] in ("applied", "referred"))}
            for r in rows]


# ------------------------------------------------------------------ answers bank (local; never sent anywhere)
SUGGESTED_ANSWERS = ["notice_period", "expected_ctc", "current_ctc", "why_this_role", "why_leaving",
                     "github", "linkedin", "portfolio", "work_authorisation", "relocation", "available_from"]


def answer_set(conn, key: str, value: str, now: datetime) -> None:
    conn.execute("INSERT INTO answers(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET "
                 "value=excluded.value, updated_at=excluded.updated_at", (key.strip().lower().replace(" ", "_"), value, iso(now)))
    conn.commit()


def answers(conn) -> dict[str, str]:
    have = {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM answers ORDER BY key")}
    return {**{k: "" for k in SUGGESTED_ANSWERS}, **have}
