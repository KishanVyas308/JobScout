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
    for k in ("education", "experience", "targets", "location", "relocation", "pay", "bond", "start", "remote"):
        out[k] = {**EMPTY[k], **(data.get(k) or {})}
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
    if not ed.get("graduation_year"):
        errs.append("education.graduation_year is required (used for batch eligibility)")
    if not profile["location"].get("home_city"):
        errs.append("location.home_city is required")
    if profile["mode"] not in ("fresher", "switcher"):
        errs.append("mode must be fresher or switcher")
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
