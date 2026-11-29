"""L0 — profile.yaml and the onboarding wizard (fresher mode). All answers stay local."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import yaml

from ..packs import Taxonomy

SKILL_LEVELS = ("comfortable", "project", "learning")
DEGREES = ["BE/BTech", "BCA", "MCA", "BSc IT", "Diploma", "Other"]
COMPANY_TYPES = ["product", "startup", "gcc", "mnc", "service", "local_software_house"]
ROLE_FAMILIES = ["backend", "frontend", "fullstack", "mobile", "qa", "devops", "data_ml", "support",
                 "security", "embedded", "software"]
DEAL_BREAKERS = ["night_shift", "us_hours", "contract_only"]

EMPTY: dict = {
    "mode": "fresher",
    "education": {"degree": "BE/BTech", "stream": "", "graduation_year": None, "cgpa": None, "backlogs": 0},
    "experience": {"kind": "fresher", "internship_months": 0, "work_months": 0},
    "targets": {"role_families": []},
    "skills": [],
    "grow_into": [],
    "projects": [],
    "github": "",
    "certifications": [],
    "location": {"home_city": "", "accepted_cities": [], "include_hubs": True, "max_commute_km": None},
    "relocation": {"willing": False, "conditions": ""},
    "pay": {"min_stipend_monthly": None, "min_ctc_annual": None, "learning_over_pay": False},
    "bond": {"max_months": 0},
    "company_types": [],
    "start": {"when": "immediate"},
    "deal_breakers": [],
    "remote": {"opt_in": False},
    "blocklist": [],
    # switcher mode only. Kept local; never written to digests, and exports are private.
    "switcher": {
        "years_experience": 0,
        "level": "mid",                      # junior | mid | senior | lead
        "skills_depth": {},                  # skill -> 1..5 (5 = expert)
        "current_ctc": {"fixed": None, "variable": None, "esop": None},
        "expected_ctc_annual": None,
        "notice_days": 60,
        "buyout_possible": False,
        "current_employer": "",
        "employer_blocklist": [],            # current employer, its clients, anyone who must not see this search
        "discreet": False,                   # no digest files, neutral dashboard title
    },
}


def load_profile(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found — run `jobscout init` (or `jobscout demo`)")
    data = yaml.safe_load(path.read_text()) or {}
    return normalise_profile(data)


def save_profile(path: Path, profile: dict) -> None:
    path.write_text(yaml.safe_dump(profile, sort_keys=False, allow_unicode=True))
    path.chmod(0o600)


def normalise_profile(data: dict) -> dict:
    tax = Taxonomy.load()
    out = {**EMPTY, **data}
    for k in ("education", "experience", "targets", "location", "relocation", "pay", "bond", "start", "remote", "switcher"):
        out[k] = {**EMPTY[k], **(data.get(k) or {})}
    sw = out["switcher"]
    sw["skills_depth"] = {tax.canon(k): max(1, min(5, int(v))) for k, v in (sw.get("skills_depth") or {}).items()}
    sw["current_ctc"] = {**EMPTY["switcher"]["current_ctc"], **(sw.get("current_ctc") or {})}
    skills = []
    for s in data.get("skills", []) or []:
        if isinstance(s, str):
            s = {"name": s, "level": "comfortable"}
        lvl = s.get("level", "comfortable")
        skills.append({"name": tax.canon(s["name"]), "level": lvl if lvl in SKILL_LEVELS else "comfortable"})
    out["skills"] = skills
    out["grow_into"] = [tax.canon(x) for x in data.get("grow_into", []) or []]
    return out


def validate(profile: dict) -> list[str]:
    errs = []
    ed = profile["education"]
    if profile["mode"] == "fresher" and not ed.get("graduation_year"):
        errs.append("education.graduation_year is required (used for batch eligibility)")
    if not profile["location"].get("home_city"):
        errs.append("location.home_city is required")
    if profile["mode"] not in ("fresher", "switcher"):
        errs.append("mode must be fresher or switcher")
    if profile["mode"] == "switcher":
        sw = profile["switcher"]
        if not sw.get("years_experience"):
            errs.append("switcher.years_experience is required")
        if sw.get("level") not in ("junior", "mid", "senior", "lead"):
            errs.append("switcher.level must be junior, mid, senior or lead")
    return errs


# ------------------------------------------------------------------ wizard
def run_wizard(ask: Callable[[str], str], say: Callable[[str], None], existing: dict | None = None) -> dict:
    p = normalise_profile(existing or {})

    def q(prompt: str, default=None, cast=str):
        shown = f" [{default}]" if default not in (None, "", []) else ""
        raw = ask(f"{prompt}{shown}: ").strip()
        if not raw:
            return default
        try:
            return cast(raw)
        except ValueError:
            say("  (could not read that, keeping the default)")
            return default

    def yes(prompt: str, default: bool) -> bool:
        raw = ask(f"{prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
        return default if not raw else raw.startswith("y")

    def lst(prompt: str, default: list) -> list:
        raw = ask(f"{prompt} (comma separated) [{', '.join(default)}]: ").strip()
        return [x.strip() for x in raw.split(",") if x.strip()] if raw else default

    say("JobScout setup — everything stays on this computer. Press Enter to keep a default.\n")
    p["mode"] = q("Mode: fresher (0-6 months) or switcher (changing companies)", p["mode"])
    if p["mode"] == "switcher":
        return _switcher_wizard(p, q, yes, lst, say)
    ed = p["education"]
    say("Education: " + ", ".join(DEGREES))
    ed["degree"] = q("Degree", ed["degree"])
    ed["stream"] = q("Stream (e.g. Computer Engineering)", ed["stream"])
    ed["graduation_year"] = q("Graduation year", ed["graduation_year"], int)
    ed["cgpa"] = q("CGPA (out of 10)", ed["cgpa"], float)
    ed["backlogs"] = q("Active backlogs", ed["backlogs"], int)
    ex = p["experience"]
    ex["internship_months"] = q("Internship months so far", ex["internship_months"], int)
    ex["work_months"] = q("Months of full-time work (0-6)", ex["work_months"], int)
    p["targets"]["role_families"] = lst("Target role families " + str(ROLE_FAMILIES), p["targets"]["role_families"])

    tax = Taxonomy.load()
    say("Skills: type each as name:level where level is comfortable, project (used in a project) or learning.")
    cur = [f"{s['name']}:{s['level']}" for s in p["skills"]]
    items = lst("Skills", cur)
    skills = []
    for it in items:
        name, _, lvl = it.partition(":")
        skills.append({"name": tax.canon(name), "level": lvl.strip() if lvl.strip() in SKILL_LEVELS else "comfortable"})
    p["skills"] = skills
    p["grow_into"] = [tax.canon(x) for x in lst("Skills you want to grow into", p["grow_into"])]
    p["github"] = q("GitHub username (optional)", p["github"])
    p["certifications"] = lst("Certifications", p["certifications"])

    loc = p["location"]
    loc["home_city"] = q("Home city", loc["home_city"])
    loc["accepted_cities"] = lst("Other cities you would accept", loc["accepted_cities"])
    loc["include_hubs"] = yes("Also consider big hubs (Bengaluru, Pune, Hyderabad...)? They rank lower", loc["include_hubs"])
    p["relocation"]["willing"] = yes("Willing to relocate?", p["relocation"]["willing"])
    if p["relocation"]["willing"]:
        p["relocation"]["conditions"] = q("Any conditions (e.g. only with accommodation help)", p["relocation"]["conditions"])
    pay = p["pay"]
    pay["learning_over_pay"] = yes("Does learning matter more than pay right now?", pay["learning_over_pay"])
    pay["min_stipend_monthly"] = q("Minimum stipend per month in INR (blank = none)", pay["min_stipend_monthly"], int)
    pay["min_ctc_annual"] = q("Minimum CTC per year in INR (blank = none)", pay["min_ctc_annual"], int)
    p["bond"]["max_months"] = q("Longest bond / service agreement you accept, in months (0 = none)", p["bond"]["max_months"], int)
    p["company_types"] = lst("Preferred company types " + str(COMPANY_TYPES), p["company_types"])
    p["deal_breakers"] = lst("Deal-breakers " + str(DEAL_BREAKERS), p["deal_breakers"])
    say("Note: many 'remote' fresher offers are fake or fee-based; remote stays off unless you opt in.")
    p["remote"]["opt_in"] = yes("Show fully remote roles?", p["remote"]["opt_in"])
    p["blocklist"] = lst("Companies to never show", p["blocklist"])
    return p


def _switcher_wizard(p: dict, q, yes, lst, say) -> dict:
    tax = Taxonomy.load()
    sw = p["switcher"]
    sw["years_experience"] = q("Years of experience", sw["years_experience"], float)
    sw["level"] = q("Your level (junior, mid, senior, lead). Roles below it are hidden: no step down", sw["level"])
    cur = [f"{k}:{v}" for k, v in sw["skills_depth"].items()]
    say("Skills with depth 1-5 (5 = expert), e.g. Python:4, AWS:2")
    depth = {}
    for it in lst("Skills", cur):
        n, _, d = it.partition(":")
        try:
            depth[tax.canon(n)] = max(1, min(5, int(d)))
        except ValueError:
            depth[tax.canon(n)] = 3
    sw["skills_depth"] = depth
    p["skills"] = [{"name": k, "level": "project" if v >= 4 else "comfortable"} for k, v in depth.items()]
    p["targets"]["role_families"] = lst("Target role families " + str(ROLE_FAMILIES), p["targets"]["role_families"])
    ctc = sw["current_ctc"]
    say("Pay stays on this computer only.")
    ctc["fixed"] = q("Current fixed CTC per year, INR", ctc["fixed"], int)
    ctc["variable"] = q("Current variable per year, INR", ctc["variable"], int)
    ctc["esop"] = q("ESOP value per year, INR (blank = none)", ctc["esop"], int)
    sw["expected_ctc_annual"] = q("Expected CTC per year, INR (roles stating less than ~90% are hidden)", sw["expected_ctc_annual"], int)
    sw["notice_days"] = q("Notice period in days", sw["notice_days"], int)
    sw["buyout_possible"] = yes("Could your employer accept a notice buyout?", sw["buyout_possible"])
    sw["current_employer"] = q("Current employer (never shown to you as an opening)", sw["current_employer"])
    sw["employer_blocklist"] = lst("Also block (its clients, anyone who must not see this search)", sw["employer_blocklist"])
    sw["discreet"] = yes("Discreet mode (no digest files, neutral dashboard title)?", sw["discreet"])
    loc = p["location"]
    loc["home_city"] = q("Home city", loc["home_city"])
    loc["accepted_cities"] = lst("Other cities you would accept", loc["accepted_cities"])
    loc["include_hubs"] = yes("Also consider big hubs?", loc["include_hubs"])
    p["relocation"]["willing"] = yes("Willing to relocate?", p["relocation"]["willing"])
    p["bond"]["max_months"] = q("Longest bond you accept, months (0 = none)", p["bond"]["max_months"], int)
    p["deal_breakers"] = lst("Deal-breakers " + str(DEAL_BREAKERS), p["deal_breakers"])
    p["remote"]["opt_in"] = yes("Show fully remote roles?", p["remote"]["opt_in"])
    return p
