"""L6 — transparent, weighted scoring with a written breakdown. Deterministic; no model involved."""
from __future__ import annotations

from datetime import datetime

from ..config import parse_iso
from ..packs import CityDB
from .l5_filters import LEVEL_RANK, job_tier

SKILL_CREDIT = {"project": 1.0, "comfortable": 0.8, "learning": 0.4}
GROW_CREDIT = 0.3
TIER_POINTS = {"A": 1.0, "B": 0.6, "C": 0.35}


def _age_days(norm: dict, first_seen: str | None, now: datetime) -> float | None:
    for s in (norm.get("posted_at"), first_seen):
        if s:
            try:
                return max(0.0, (now - parse_iso(s[:19] if "T" in s else s + "T00:00:00")).total_seconds() / 86400)
            except ValueError:
                continue
    return None


def _city_frac(norm, profile, cities):
    tier = job_tier(norm, profile, cities)
    if tier:
        return TIER_POINTS[tier], f"Tier {tier}: {', '.join(norm['cities'])}", tier
    if norm["remote"] and profile["remote"].get("opt_in"):
        return 0.5, "remote (opted in)", None
    return 0.3, "location not stated or unclear", None


def _freshness_frac(norm, first_seen, now):
    age = _age_days(norm, first_seen, now)
    if age is None:
        return 0.5, "posting date unknown"
    return (1.0 if age <= 3 else 0.7 if age <= 14 else 0.4 if age <= 30 else 0.1), f"{age:.0f} days old"


def score_job(norm: dict, profile: dict, cities: CityDB, cfg: dict, now: datetime,
              first_seen: str | None = None) -> dict:
    if profile["mode"] == "switcher":
        return _score_switcher(norm, profile, cities, cfg, now, first_seen)
    w = dict(cfg["scoring"]["weights_fresher"])
    total_w = sum(w.values()) or 1
    comps: dict[str, dict] = {}

    def put(name: str, frac: float, reason: str) -> None:
        frac = max(0.0, min(1.0, frac))
        comps[name] = {"weight": w[name], "points": round(w[name] * frac / total_w * 100, 1), "reason": reason}

    # --- skills you can show (25)
    mine = {s["name"]: s["level"] for s in profile["skills"]}
    grow = set(profile.get("grow_into", []))
    jskills = norm["skills"]
    matched, gaps, credit = [], [], 0.0
    for s in jskills:
        if s in mine:
            credit += SKILL_CREDIT[mine[s]]
            matched.append(f"{s} ({mine[s]})")
        elif s in grow:
            credit += GROW_CREDIT
            matched.append(f"{s} (you want to grow into it)")
        else:
            gaps.append(s)
    coverage = credit / len(jskills) if jskills else 0.5
    targets = profile["targets"]["role_families"]
    fam = norm["role_family"]
    role_fit = 1.0 if fam in targets else 0.6 if fam == "software" else 0.2
    put("skills", 0.75 * coverage + 0.25 * role_fit,
        (f"{len(matched)} of {len(jskills)} listed skills match" if jskills else "no skills listed, neutral")
        + f"; role family '{fam}' " + ("is one of your targets" if fam in targets else "is not a stated target"))

    # --- fresher-friendliness (20)
    e = norm["exp"]
    if e["min"] is None:
        ff, why = 0.5, "experience not stated"
    elif e["level"] in ("intern", "fresher") or e["min"] == 0:
        ff, why = 1.0, f"open to freshers ({e['level']})"
    elif e["min"] <= 1:
        ff, why = 0.7, f"asks for about {e['min']:g} year"
    else:
        ff, why = 0.0, f"asks for {e['min']:g}+ years"
    if norm["signals"]["fresher_signals"] and ff < 1:
        ff = min(1.0, ff + 0.1)
        why += " (fresher wording present)"
    put("fresher_friendly", ff, why)

    # --- city and commute (15)
    frac, why, tier = _city_frac(norm, profile, cities)
    put("city", frac, why)

    # --- learning value (15)
    lv, why = 0.4, ["baseline"]
    if norm["signals"]["learning"]:
        lv += 0.2
        why.append("mentions mentoring or training")
    if any(s in grow for s in jskills):
        lv += 0.2
        why.append("uses skills you want to grow into")
    if norm["company_type"] in profile.get("company_types", []):
        lv += 0.2
        why.append(f"{norm['company_type']} company is a preferred type")
    put("learning", lv, "; ".join(why))

    # --- pay (10), only when stated
    pay, st, ctc = profile["pay"], norm["stipend"], norm["ctc"]
    if pay.get("learning_over_pay"):
        put("pay", 0.7, "you said learning matters more than pay")
    elif st and pay.get("min_stipend_monthly"):
        r = st["monthly_max"] / pay["min_stipend_monthly"]
        put("pay", 1.0 if r >= 1.3 else 0.8 if r >= 1 else 0.2, f"stipend up to ₹{st['monthly_max']:,}/month")
    elif ctc and pay.get("min_ctc_annual"):
        r = ctc["annual_max"] / pay["min_ctc_annual"]
        put("pay", 1.0 if r >= 1.3 else 0.8 if r >= 1 else 0.2, f"CTC up to ₹{ctc['annual_max']:,}/yr")
    elif st or ctc:
        put("pay", 0.6, "pay stated, no floor set in your profile")
    else:
        put("pay", 0.5, "pay not stated (neutral)")

    # --- terms (10)
    b = norm["bond"]
    if b["has_bond"]:
        put("terms", 0.1, f"bond or service agreement ({b['bond_months'] or '?'} months)")
    else:
        conv = norm["signals"]["conversion"]
        put("terms", 0.7 + (0.3 if conv else 0), "no bond mentioned" + ("; conversion to full-time mentioned" if conv else ""))

    # --- freshness (5)
    frac, why = _freshness_frac(norm, first_seen, now)
    put("freshness", frac, why)

    score = round(sum(c["points"] for c in comps.values()))
    return {"score": score, "components": comps, "matched_skills": matched, "gaps": gaps, "tier": tier}


def _score_switcher(norm, profile, cities, cfg, now, first_seen) -> dict:
    """Switcher mode: depth, level, pay and notice fit lead. Same transparency: a reason for every component."""
    w = dict(cfg["scoring"]["weights_switcher"])
    total_w = sum(w.values()) or 1
    comps: dict[str, dict] = {}
    sw = profile["switcher"]

    def put(name, frac, reason):
        frac = max(0.0, min(1.0, frac))
        comps[name] = {"weight": w[name], "points": round(w[name] * frac / total_w * 100, 1), "reason": reason}

    depth = sw.get("skills_depth", {})
    jskills = norm["skills"]
    matched, gaps, credit = [], [], 0.0
    for s in jskills:
        d = depth.get(s)
        if d:
            credit += 0.3 + 0.7 * (d / 5)
            matched.append(f"{s} (depth {d}/5)")
        else:
            gaps.append(s)
    coverage = credit / len(jskills) if jskills else 0.5
    targets = profile["targets"]["role_families"]
    fam = norm["role_family"]
    fit = 1.0 if fam in targets else 0.6 if fam == "software" else 0.2
    put("skills", 0.8 * coverage + 0.2 * fit,
        (f"{len(matched)} of {len(jskills)} listed skills match, weighted by your depth" if jskills else "no skills listed, neutral")
        + f"; role family '{fam}' " + ("is one of your targets" if fam in targets else "is not a stated target"))

    want = LEVEL_RANK.get(sw.get("level", "mid"), 2)
    jl = norm["exp"]["level"]
    if jl not in LEVEL_RANK:
        put("level", 0.5, "level not stated")
    else:
        diff = LEVEL_RANK[jl] - want
        put("level", 1.0 if diff == 0 else 0.8 if diff == 1 else 0.4 if diff > 1 else 0.0,
            f"{jl}-level role vs your {sw.get('level')} level" + (" (a step up)" if diff > 0 else " (a step down)" if diff < 0 else ""))

    exp_ctc, ctc = sw.get("expected_ctc_annual"), norm["ctc"]
    if ctc and exp_ctc:
        r = ctc["annual_max"] / exp_ctc
        put("pay", 1.0 if r >= 1.2 else 0.85 if r >= 1.0 else 0.5 if r >= 0.9 else 0.1,
            f"up to ₹{ctc['annual_max']:,}/yr vs your expected ₹{exp_ctc:,}")
    else:
        put("pay", 0.5, "pay not stated (neutral)")

    nd, mine = norm["notice_days"], sw.get("notice_days") or 0
    if nd is None:
        put("notice", 0.6, "notice expectation not stated")
    elif mine <= nd:
        put("notice", 1.0, f"role accepts up to {nd} days; your notice is {mine}")
    else:
        put("notice", 0.3 if sw.get("buyout_possible") else 0.0, f"role wants {nd} days; your notice is {mine}")

    frac, why, tier = _city_frac(norm, profile, cities)
    put("city", frac, why)
    b = norm["bond"]
    put("terms", 0.1 if b["has_bond"] else 0.8, "bond or service agreement" if b["has_bond"] else "no bond mentioned")
    frac, why = _freshness_frac(norm, first_seen, now)
    put("freshness", frac, why)
    return {"score": round(sum(c["points"] for c in comps.values())), "components": comps,
            "matched_skills": matched, "gaps": gaps, "tier": tier}


def explain(breakdown: dict) -> list[str]:
    lines = []
    for name, c in sorted(breakdown["components"].items(), key=lambda kv: -kv[1]["points"]):
        lines.append(f"{name}: {c['points']:.0f}/{c['weight']} — {c['reason']}")
    for a in breakdown.get("adjustments", []):
        lines.append(f"{a['label']}: {a['points']:+d} — {a['reason']}")
    return lines
