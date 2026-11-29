"""L5 — hard filters. Every exclusion carries a reason; nothing is dropped silently."""
from __future__ import annotations

import re

from ..packs import CityDB

_DEGREE_GROUP = {"be/btech": "btech", "btech": "btech", "be": "btech", "bca": "bca", "mca": "mca",
                 "bsc it": "bsc_it", "bsc": "bsc_it", "diploma": "diploma"}
LEVEL_RANK = {"intern": 0, "fresher": 0, "junior": 1, "mid": 2, "senior": 3, "lead": 4}


def user_degree_group(profile: dict) -> str | None:
    d = (profile["education"].get("degree") or "").lower().replace(".", "").strip()
    return _DEGREE_GROUP.get(d)


def job_tier(norm: dict, profile: dict, cities: CityDB) -> str | None:
    """Best tier among the job's cities (multi-city postings count once, at their best tier)."""
    order = {"A": 0, "B": 1, "C": 2}
    tiers = [t for c in norm["cities"] if (t := cities.tier(c, profile))]
    if not tiers:
        return None
    return min(tiers, key=order.get)


_SOFTWARE_TITLE = re.compile(r"engineer|developer|programmer|architect|\bsde\b|technical staff|technologist|devops|\bsre\b|\bqa\b|sdet|tester", re.I)
_OTHER_DISCIPLINE = re.compile(r"\b(sales|mechanical|civil|electrical|chemical|field|process|site|plant|production|manufacturing|"
                               r"customer success|account|pre-?sales)\s+engineer", re.I)


def looks_like_software(norm: dict) -> bool:
    if norm["role_family"] != "other" or norm.get("kind", "job") == "lead" or len(norm["skills"]) >= 2:
        return True
    t = norm["title"]
    return bool(_SOFTWARE_TITLE.search(t) and not _OTHER_DISCIPLINE.search(t))


def blocked_names(profile: dict) -> list[str]:
    sw = profile.get("switcher") or {}
    names = [*profile.get("blocklist", [])]
    if profile["mode"] == "switcher":
        names += [sw.get("current_employer", ""), *sw.get("employer_blocklist", [])]
    return [n.strip() for n in names if n and n.strip()]


def _fresher_checks(norm, profile, cfg, out, warn) -> None:
    cap = cfg["filters"]["fresher_max_exp_years"] + profile["experience"].get("work_months", 0) / 12
    emin = norm["exp"]["min"]
    if emin is not None and emin > cap:
        out("experience", f"asks for {emin:g}+ years; your limit is about {cap:g}")
    elif emin is None:
        warn.append("experience requirement not stated")

    el, ed = norm["eligibility"], profile["education"]
    gy = ed.get("graduation_year")
    if el["batches"] and gy and gy not in el["batches"]:
        out("batch", f"open to {', '.join(map(str, el['batches']))} batches; yours is {gy}")
    grp = user_degree_group(profile)
    if el["degrees"] and "any_graduate" not in el["degrees"] and grp and grp not in el["degrees"]:
        out("degree", f"degrees allowed: {', '.join(el['degrees'])}; yours is {ed.get('degree')}")
    cg = ed.get("cgpa")
    if cg is not None:
        if el["min_percent"] and cg * 9.5 < el["min_percent"]:
            out("percent", f"needs {el['min_percent']:g}% (your CGPA {cg} is about {cg * 9.5:.0f}%, approximate conversion)")
        elif el["min_percent"] and cg * 9.5 < el["min_percent"] + 4:
            warn.append(f"{el['min_percent']:g}% cut-off is close to your approximate {cg * 9.5:.0f}%")
        if el["min_cgpa"] and cg < el["min_cgpa"]:
            out("cgpa", f"needs CGPA {el['min_cgpa']:g}; yours is {cg}")
    if el["no_backlogs"] and (ed.get("backlogs") or 0) > 0:
        out("backlogs", "asks for no backlogs")

    pay = profile["pay"]
    if not pay.get("learning_over_pay"):
        st, ctc = norm["stipend"], norm["ctc"]
        if st and pay.get("min_stipend_monthly") and st["monthly_max"] < pay["min_stipend_monthly"]:
            out("stipend", f"stipend up to ₹{st['monthly_max']:,}/month is below your ₹{pay['min_stipend_monthly']:,} floor")
        elif st and pay.get("min_stipend_monthly") and st["monthly_max"] < pay["min_stipend_monthly"] * 1.15:
            warn.append("stipend is only just above your floor")
        if ctc and pay.get("min_ctc_annual") and ctc["annual_max"] < pay["min_ctc_annual"]:
            out("ctc", f"CTC up to ₹{ctc['annual_max']:,}/yr is below your ₹{pay['min_ctc_annual']:,} floor")


def _switcher_checks(norm, profile, cfg, out, warn) -> None:
    sw = profile["switcher"]
    years = float(sw.get("years_experience") or 0)
    want = LEVEL_RANK.get(sw.get("level", "mid"), 2)
    jl = norm["exp"]["level"]
    if jl in LEVEL_RANK and LEVEL_RANK[jl] < want:
        out("level", f"{'an' if jl[0] in 'aeiou' else 'a'} {jl}-level role is a step down from your {sw.get('level')} level")
    emin = norm["exp"]["min"]
    stretch = cfg["filters"]["switcher_stretch_years"]
    if emin is not None and emin > years + stretch:
        out("experience", f"asks for {emin:g}+ years; you have {years:g}")
    elif emin is not None and emin > years:
        warn.append(f"asks for {emin:g}+ years; you have {years:g} (a stretch)")
    # notice period: the role states the longest notice it will wait for
    nd, mine = norm["notice_days"], sw.get("notice_days") or 0
    if nd is not None and mine > nd:
        if norm.get("notice_soft") and nd == 0:
            warn.append("prefers immediate joiners; your notice is " + str(mine))
        elif sw.get("buyout_possible"):
            warn.append(f"wants joining within {nd} days; your notice is {mine}, so you would need a buyout")
        else:
            out("notice", f"wants joining within {nd} days; your notice is {mine} and you cannot buy it out")
    # pay: stated pay must reach the expected CTC (within tolerance)
    exp_ctc, tol = sw.get("expected_ctc_annual"), cfg["filters"]["switcher_pay_tolerance"]
    if norm["ctc"] and exp_ctc and norm["ctc"]["annual_max"] < exp_ctc * tol:
        out("ctc", f"CTC up to ₹{norm['ctc']['annual_max']:,}/yr is below your expected ₹{exp_ctc:,}")
    elif norm["ctc"] and exp_ctc and norm["ctc"]["annual_max"] < exp_ctc:
        warn.append("stated pay is just under your expected CTC")
    if norm["stipend"] and not norm["ctc"]:
        out("stipend", "only a stipend is stated; this looks like an internship or trainee role")


def apply_filters(norm: dict, profile: dict, cities: CityDB, cfg: dict) -> tuple[list[dict], list[str]]:
    """Return (exclusions, warnings). Empty exclusions = the lead passes."""
    ex: list[dict] = []
    warn: list[str] = []

    def out(code: str, msg: str) -> None:
        ex.append({"code": code, "message": msg})

    # employer block list (switcher mode adds the current employer, its clients and anyone to avoid)
    hay = f"{norm['company']}\n{norm['title']}\n{norm['description']}".lower()
    for b in blocked_names(profile):
        if b.lower() in norm["company"].lower():
            out("blocklist", f"{norm['company']} is on your block list")
        elif profile["mode"] == "switcher" and re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", hay):
            out("blocklist", f"the posting mentions {b}, which is on your block list (client or employer)")

    # JobScout is for software people: a non-software title with no real tech skills in its text is filtered, visibly
    if cfg["filters"].get("software_only", True) and not looks_like_software(norm):
        out("not_software", f"'{norm['title']}' does not look like a software role (no software title or skills found)")

    if profile["mode"] == "fresher":
        _fresher_checks(norm, profile, cfg, out, warn)
    else:
        _switcher_checks(norm, profile, cfg, out, warn)

    # city tier and remote
    tier = job_tier(norm, profile, cities)
    if norm["cities"]:
        if tier is None:
            out("city", f"{', '.join(norm['cities'])} is outside your accepted cities")
        elif tier == "C" and not profile["relocation"].get("willing"):
            out("relocation", f"{', '.join(norm['cities'])} needs relocation, which you have not accepted")
        elif tier == "C":
            warn.append("big-hub role: you would have to relocate")
    elif norm.get("foreign_region"):
        out("region", f"listed for {norm['location_raw']!r}, which is outside India")
    elif norm["location_raw"].strip() and not norm["remote"]:
        if re.search(r"\bindia\b", norm["location_raw"], re.I):
            warn.append(f"{norm['location_raw']!r} is in India but not in JobScout's city packs, so its tier is unknown")
        else:
            out("city", f"{norm['location_raw']!r} is not a city JobScout knows, so it cannot be one of your accepted cities")
    elif norm["remote"]:
        if not profile["remote"].get("opt_in"):
            out("remote", "fully remote, and you have not opted in to remote roles "
                          "(many remote fresher offers are fake or fee-based)")
    else:
        warn.append("location not stated")
    if norm["remote"] and norm.get("foreign_region") and norm["cities"]:
        out("region", f"remote, but listed for {norm['location_raw']!r}, which is outside India")
    if norm["remote"] and norm["cities"] and not profile["remote"].get("opt_in") and norm["work_mode"]["mode"] == "remote":
        out("remote", "fully remote, and you have not opted in to remote roles")

    # bond
    bond = norm["bond"]
    limit = profile["bond"].get("max_months", 0) or 0
    if bond["has_bond"]:
        months = bond["bond_months"]
        if months is None:
            if limit == 0:
                out("bond", "mentions a bond or service agreement (length not stated)")
            else:
                warn.append("bond length not stated")
        elif months > limit:
            out("bond", f"bond of {months} months; your limit is {limit}")

    # deal-breakers
    for db in profile.get("deal_breakers", []):
        if norm["signals"].get(db):
            out("deal_breaker", f"deal-breaker: {db.replace('_', ' ')}")
    return ex, warn
