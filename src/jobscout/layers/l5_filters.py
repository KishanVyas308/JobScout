"""L5 — hard filters. Every exclusion carries a reason; nothing is dropped silently."""
from __future__ import annotations

import re

from ..packs import CityDB

_DEGREE_GROUP = {"be/btech": "btech", "btech": "btech", "be": "btech", "bca": "bca", "mca": "mca",
                 "bsc it": "bsc_it", "bsc": "bsc_it", "diploma": "diploma"}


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


def apply_filters(norm: dict, profile: dict, cities: CityDB, cfg: dict) -> tuple[list[dict], list[str]]:
    """Return (exclusions, warnings). Empty exclusions = the lead passes."""
    ex: list[dict] = []
    warn: list[str] = []

    def out(code: str, msg: str) -> None:
        ex.append({"code": code, "message": msg})

    # employer block list
    for b in profile.get("blocklist", []):
        if b and b.lower() in norm["company"].lower():
            out("blocklist", f"{norm['company']} is on your block list")

    # experience (fresher mode)
    if profile["mode"] == "fresher":
        cap = cfg["filters"]["fresher_max_exp_years"] + profile["experience"].get("work_months", 0) / 12
        emin = norm["exp"]["min"]
        if emin is not None and emin > cap:
            out("experience", f"asks for {emin:g}+ years; your limit is about {cap:g}")
        elif emin is None:
            warn.append("experience requirement not stated")

    # eligibility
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

    # city tier and remote
    tier = job_tier(norm, profile, cities)
    if norm["cities"]:
        if tier is None:
            out("city", f"{', '.join(norm['cities'])} is outside your accepted cities")
        elif tier == "C" and not profile["relocation"].get("willing"):
            out("relocation", f"{', '.join(norm['cities'])} needs relocation, which you have not accepted")
        elif tier == "C":
            warn.append("big-hub role: you would have to relocate")
    elif norm["remote"]:
        if not profile["remote"].get("opt_in"):
            out("remote", "fully remote, and you have not opted in to remote roles "
                          "(many remote fresher offers are fake or fee-based)")
    else:
        warn.append("location not stated")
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

    # pay floors (only when the posting states pay)
    pay = profile["pay"]
    if not pay.get("learning_over_pay"):
        st, ctc = norm["stipend"], norm["ctc"]
        if st and pay.get("min_stipend_monthly") and st["monthly_max"] < pay["min_stipend_monthly"]:
            out("stipend", f"stipend up to ₹{st['monthly_max']:,}/month is below your ₹{pay['min_stipend_monthly']:,} floor")
        elif st and pay.get("min_stipend_monthly") and st["monthly_max"] < pay["min_stipend_monthly"] * 1.15:
            warn.append("stipend is only just above your floor")
        if ctc and pay.get("min_ctc_annual") and ctc["annual_max"] < pay["min_ctc_annual"]:
            out("ctc", f"CTC up to ₹{ctc['annual_max']:,}/yr is below your ₹{pay['min_ctc_annual']:,} floor")

    # deal-breakers
    for db in profile.get("deal_breakers", []):
        if norm["signals"].get(db):
            out("deal_breaker", f"deal-breaker: {db.replace('_', ' ')}")
    return ex, warn
