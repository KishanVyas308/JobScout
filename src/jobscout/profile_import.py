"""Import a profile from JSON (usually written by an AI chatbot from your resume).

The JSON format is exactly the structure of profile.yaml, so nothing is lost either way. This module does three things:

  * `build_prompt()`   the prompt you give an AI so it interviews you and returns the JSON (kept in sync with the code),
  * `parse_profile()`  forgiving parsing: accepts a pasted chat reply with code fences and chatter around the JSON,
                       tidies sloppy values ("B.Tech", "Full-Stack", "₹10,000"), and explains every problem by field path,
  * everything stays local: nothing here talks to the network or to an AI.
"""
from __future__ import annotations

import copy
import difflib
import json
import re

from .layers import l0_profile
from .packs import CityDB, Taxonomy

MAX_CHARS = 200_000

# ------------------------------------------------------------------ vocabularies (and the aliases AI chatbots tend to produce)
_K = lambda s: re.sub(r"[^a-z0-9]+", "", str(s).lower())

ROLE_ALIASES = {
    **{_K(f): f for f in l0_profile.ROLE_FAMILIES},
    "backenddeveloper": "backend", "backendengineer": "backend", "frontenddeveloper": "frontend", "fullstackdeveloper": "fullstack",
    "mobiledeveloper": "mobile", "android": "mobile", "ios": "mobile", "flutter": "mobile", "reactnative": "mobile",
    "testing": "qa", "tester": "qa", "sdet": "qa", "qaautomation": "qa", "qatesting": "qa", "manualtesting": "qa",
    "sre": "devops", "cloud": "devops", "cloudengineer": "devops", "infrastructure": "devops",
    "datascience": "data_ml", "datascientist": "data_ml", "ml": "data_ml", "ai": "data_ml", "machinelearning": "data_ml",
    "dataanalyst": "data_ml", "dataengineer": "data_ml", "data": "data_ml", "analytics": "data_ml", "aiml": "data_ml",
    "technicalsupport": "support", "supportengineer": "support", "infosec": "security", "cybersecurity": "security",
    "firmware": "embedded", "iot": "embedded", "softwareengineer": "software", "softwaredeveloper": "software", "sde": "software",
}
TYPE_ALIASES = {
    **{_K(t): t for t in l0_profile.COMPANY_TYPES},
    "itservices": "service", "servicebased": "service", "consultancy": "service", "services": "service", "mncs": "mnc",
    "products": "product", "productbased": "product", "startups": "startup", "globalcapabilitycenter": "gcc",
    "localsoftwarehouse": "local_software_house", "softwarehouse": "local_software_house", "localsoftware": "local_software_house",
}
BREAKER_ALIASES = {
    **{_K(b): b for b in l0_profile.DEAL_BREAKERS},
    "nightshifts": "night_shift", "night": "night_shift", "usshift": "us_hours", "ustimings": "us_hours", "ustime": "us_hours",
    "usshifts": "us_hours", "contract": "contract_only", "contractrole": "contract_only", "contractbasis": "contract_only",
}
DEGREE_ALIASES = {
    "bebtech": "BE/BTech", "btech": "BE/BTech", "be": "BE/BTech", "betech": "BE/BTech", "bachelorofengineering": "BE/BTech",
    "bacheloroftechnology": "BE/BTech", "engineering": "BE/BTech", "bca": "BCA", "mca": "MCA", "bscit": "BSc IT", "bsc": "BSc IT",
    "bsccs": "BSc IT", "bscit/cs": "BSc IT", "diploma": "Diploma", "other": "Other", "mtech": "Other", "msc": "Other", "mscit": "Other",
}
LEVELS = ("junior", "mid", "senior", "lead")
_SKILL_RANK = {"learning": 0, "comfortable": 1, "project": 2}

SECTIONS = {
    "education": {"degree", "stream", "graduation_year", "cgpa", "backlogs"},
    "experience": {"kind", "internship_months", "work_months"},
    "targets": {"role_families"},
    "location": {"home_city", "accepted_cities", "include_hubs", "max_commute_km"},
    "relocation": {"willing", "conditions"},
    "pay": {"min_stipend_monthly", "min_ctc_annual", "learning_over_pay"},
    "bond": {"max_months"},
    "start": {"when"},
    "remote": {"opt_in"},
    "switcher": {"years_experience", "level", "skills_depth", "current_ctc", "expected_ctc_annual", "notice_days",
                 "buyout_possible", "current_employer", "employer_blocklist", "discreet"},
}
TOP_LEVEL = {"mode", "skills", "grow_into", "projects", "github", "certifications", "company_types", "deal_breakers", "blocklist"} | set(SECTIONS)


class Problems:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def error(self, path: str, msg: str) -> None:
        self.errors.append({"path": path, "message": msg})

    def warn(self, path: str, msg: str) -> None:
        self.warnings.append({"path": path, "message": msg})


# ------------------------------------------------------------------ extraction and primitive coercions
def extract_json_object(text: str) -> str | None:
    """Pull the JSON object out of a pasted chat reply: strips ``` fences and any text before or after the braces."""
    t = (text or "").strip().lstrip("﻿")
    fenced = re.search(r"```(?:json|JSON)?\s*(\{.*?\})\s*```", t, re.S)
    if fenced:
        t = fenced.group(1)
    start = t.find("{")
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return t[start: i + 1]
    return t[start:]            # unbalanced: let json.loads report the exact problem


def _bool(v, path, pb: Problems, default=False) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "yes", "y", "1"):
        return True
    if isinstance(v, str) and v.strip().lower() in ("false", "no", "n", "0", ""):
        return False
    if v is None:
        return default
    pb.error(path, f"must be true or false (got {v!r})")
    return default


def _num(v, path, pb: Problems, *, cast=int, lo=None, hi=None, hint=""):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        pb.error(path, "must be a number" + hint)
        return None
    if isinstance(v, str):
        raw = v
        if re.search(r"lpa|lakh|lac|\bcr\b|crore|\d\s*k\b|per\s*(month|year|annum)|/", raw, re.I):
            pb.error(path, f"{raw!r} is not a plain number. Write the full amount in rupees, for example 300000 for 3 LPA{hint}")
            return None
        v = re.sub(r"[₹,\s]|rs\.?|inr", "", raw, flags=re.I)
    try:
        n = float(v)
    except (TypeError, ValueError):
        pb.error(path, f"must be a number (got {v!r}){hint}")
        return None
    if lo is not None and n < lo or hi is not None and n > hi:
        pb.error(path, f"{n:g} is outside the allowed range {lo:g} to {hi:g}{hint}")
        return None
    return int(round(n)) if cast is int else n


def _text(v, path, pb: Problems) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        pb.error(path, "must be text")
        return ""
    return str(v).strip()


def _list(v, path, pb: Problems) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"[,\n;]", v) if x.strip()]
    if not isinstance(v, list):
        pb.error(path, "must be a list, like [\"a\", \"b\"]")
        return []
    return v


def _enum_list(v, path, pb: Problems, aliases: dict, allowed: list[str]) -> list[str]:
    out = []
    for i, item in enumerate(_list(v, path, pb)):
        got = aliases.get(_K(item))
        if got is None:
            pb.error(f"{path}[{i}]", f"{item!r} is not allowed. Use one of: {', '.join(allowed)}")
        elif got not in out:
            out.append(got)
    return out


def _section(data: dict, name: str, pb: Problems) -> dict:
    v = data.get(name)
    if v is None:
        return {}
    if not isinstance(v, dict):
        pb.error(name, "must be an object, like {\"key\": value}")
        return {}
    for k in v:
        if k not in SECTIONS[name]:
            pb.warn(f"{name}.{k}", "unknown field, ignored")
    return v


# ------------------------------------------------------------------ cities
def _city(name: str, cities: CityDB) -> tuple[str | None, str | None]:
    """(canonical city or None, 'did you mean' suggestion or None)"""
    found = cities.resolve(name)["cities"]
    if found:
        return found[0], None
    pool = list(cities.cities) + [a for a in cities.alias if len(a) > 3]
    close = difflib.get_close_matches(name.lower().strip(), [p.lower() for p in pool], n=1, cutoff=0.7)
    if close:
        pick = next(p for p in pool if p.lower() == close[0])
        return None, cities.alias.get(pick.lower(), pick) if pick.lower() in cities.alias else pick
    return None, None


# ------------------------------------------------------------------ the validator
def parse_profile(text: str) -> dict:
    """Return {"profile": dict | None, "errors": [...], "warnings": [...]}. `profile` is set only when there are no errors."""
    pb = Problems()
    if not text or not text.strip():
        pb.error("", "nothing to import: paste the JSON (or upload the file)")
        return {"profile": None, **_out(pb)}
    if len(text) > MAX_CHARS:
        pb.error("", f"that is too large to be a profile (over {MAX_CHARS // 1000} KB)")
        return {"profile": None, **_out(pb)}
    blob = extract_json_object(text)
    if blob is None:
        pb.error("", "I could not find a JSON object (something that starts with { and ends with }). "
                     "Paste the AI's final answer, or just the part in the code block.")
        return {"profile": None, **_out(pb)}
    try:
        data = json.loads(blob)
    except json.JSONDecodeError as e:
        pb.error("", f"this is not valid JSON: {e.msg} at line {e.lineno}, column {e.colno}. "
                     "Common causes: a trailing comma, single quotes instead of double quotes, or a comment.")
        return {"profile": None, **_out(pb)}
    if not isinstance(data, dict):
        pb.error("", "the JSON must be one object, like {\"mode\": \"fresher\", ...}")
        return {"profile": None, **_out(pb)}
    profile = _build(data, pb)
    return {"profile": None if pb.errors else profile, **_out(pb)}


def _out(pb: Problems) -> dict:
    bad = {e["path"] for e in pb.errors}                # a note about a field that already has an error would only confuse
    return {"errors": pb.errors, "warnings": [w for w in pb.warnings if w["path"] not in bad]}


def _build(data: dict, pb: Problems) -> dict:
    tax, cities = Taxonomy.load(), CityDB.load()
    p = copy.deepcopy(l0_profile.EMPTY)
    for k in data:
        if k not in TOP_LEVEL:
            pb.warn(k, "unknown field, ignored")

    mode = _text(data.get("mode"), "mode", pb).lower() or "fresher"
    if mode not in ("fresher", "switcher"):
        pb.error("mode", f"must be \"fresher\" or \"switcher\" (got {mode!r})")
        mode = "fresher"
    p["mode"] = mode

    # education
    ed, edp = _section(data, "education", pb), p["education"]
    deg = _text(ed.get("degree"), "education.degree", pb)
    if deg:
        mapped = DEGREE_ALIASES.get(_K(deg))
        if mapped is None:
            pb.warn("education.degree", f"{deg!r} is not one of {', '.join(l0_profile.DEGREES)}; the degree filter will not recognise it")
        edp["degree"] = mapped or deg
    edp["stream"] = _text(ed.get("stream"), "education.stream", pb)
    edp["graduation_year"] = _num(ed.get("graduation_year"), "education.graduation_year", pb, lo=2000, hi=2035)
    edp["cgpa"] = _num(ed.get("cgpa"), "education.cgpa", pb, cast=float, lo=0, hi=10, hint=" (CGPA out of 10)")
    edp["backlogs"] = _num(ed.get("backlogs"), "education.backlogs", pb, lo=0, hi=50) or 0
    if mode == "fresher":
        if not edp["graduation_year"]:
            pb.error("education.graduation_year", "is required for freshers (it decides which batch-only postings you can apply to)")
        if edp["cgpa"] is None:
            pb.warn("education.cgpa", "not given: postings with a minimum CGPA or percentage cannot be checked for you")

    # experience
    ex, exp_ = _section(data, "experience", pb), p["experience"]
    exp_["internship_months"] = _num(ex.get("internship_months"), "experience.internship_months", pb, lo=0, hi=120) or 0
    exp_["work_months"] = _num(ex.get("work_months"), "experience.work_months", pb, lo=0, hi=600) or 0
    if mode == "fresher" and exp_["work_months"] > 12:
        pb.warn("experience.work_months", f"{exp_['work_months']} months of work is more than a fresher usually has; consider mode \"switcher\"")

    # targets, skills
    p["targets"]["role_families"] = _enum_list(_section(data, "targets", pb).get("role_families"), "targets.role_families", pb,
                                               ROLE_ALIASES, l0_profile.ROLE_FAMILIES)
    if not p["targets"]["role_families"]:
        pb.warn("targets.role_families", "no role families given: every kind of software role will rank as a weaker match")
    p["skills"] = _skills(data.get("skills"), tax, pb)
    p["grow_into"] = _names(data.get("grow_into"), "grow_into", tax, pb)
    if not p["skills"]:
        pb.warn("skills", "no skills given: scores will be much less useful")
    p["projects"] = _projects(data.get("projects"), tax, pb)
    p["github"] = _text(data.get("github"), "github", pb).removeprefix("https://github.com/").strip("/")
    p["certifications"] = [_text(c, f"certifications[{i}]", pb) for i, c in enumerate(_list(data.get("certifications"), "certifications", pb))]

    # places
    loc, lp = _section(data, "location", pb), p["location"]
    home = _text(loc.get("home_city"), "location.home_city", pb)
    if not home:
        pb.error("location.home_city", "is required: JobScout ranks your home city first")
    else:
        canon, suggestion = _city(home, cities)
        if canon is None:
            pb.error("location.home_city", f"{home!r} is not a city JobScout knows" + (f". Did you mean {suggestion}?" if suggestion else
                     ". Use the main city name, for example Ahmedabad, Vadodara, Surat, Indore or Pune"))
        lp["home_city"] = canon or home
    accepted = []
    for i, c in enumerate(_list(loc.get("accepted_cities"), "location.accepted_cities", pb)):
        canon, suggestion = _city(str(c), cities)
        if canon is None and suggestion:
            canon = cities.resolve(suggestion)["cities"][0] if cities.resolve(suggestion)["cities"] else suggestion
            pb.warn(f"location.accepted_cities[{i}]", f"{str(c)!r} looks like a typo, so it was corrected to {canon}")
        elif canon is None:
            pb.warn(f"location.accepted_cities[{i}]", f"{str(c)!r} is not a city JobScout knows, so jobs there cannot be matched")
        if (canon or str(c).strip()) not in accepted and (canon or str(c).strip()) != lp["home_city"]:
            accepted.append(canon or str(c).strip())
    lp["accepted_cities"] = accepted
    lp["include_hubs"] = _bool(loc.get("include_hubs"), "location.include_hubs", pb, default=True) if "include_hubs" in loc else True
    rel = _section(data, "relocation", pb)
    p["relocation"] = {"willing": _bool(rel.get("willing"), "relocation.willing", pb), "conditions": _text(rel.get("conditions"), "relocation.conditions", pb)}

    # money, terms, preferences
    pay, pp = _section(data, "pay", pb), p["pay"]
    pp["min_stipend_monthly"] = _num(pay.get("min_stipend_monthly"), "pay.min_stipend_monthly", pb, lo=0, hi=1_000_000, hint=" (rupees per month)")
    pp["min_ctc_annual"] = _num(pay.get("min_ctc_annual"), "pay.min_ctc_annual", pb, lo=0, hi=100_000_000, hint=" (rupees per year)")
    pp["learning_over_pay"] = _bool(pay.get("learning_over_pay"), "pay.learning_over_pay", pb)
    p["bond"]["max_months"] = _num(_section(data, "bond", pb).get("max_months"), "bond.max_months", pb, lo=0, hi=120) or 0
    p["company_types"] = _enum_list(data.get("company_types"), "company_types", pb, TYPE_ALIASES, l0_profile.COMPANY_TYPES)
    p["deal_breakers"] = _enum_list(data.get("deal_breakers"), "deal_breakers", pb, BREAKER_ALIASES, l0_profile.DEAL_BREAKERS)
    p["remote"]["opt_in"] = _bool(_section(data, "remote", pb).get("opt_in"), "remote.opt_in", pb)
    p["blocklist"] = [_text(c, f"blocklist[{i}]", pb) for i, c in enumerate(_list(data.get("blocklist"), "blocklist", pb)) if str(c).strip()]
    p["start"] = {"when": _text(_section(data, "start", pb).get("when"), "start.when", pb) or "immediate"}

    _switcher(data, p, mode, tax, pb)
    errs = l0_profile.validate(l0_profile.normalise_profile(p)) if not pb.errors else []
    for e in errs:                                   # the engine's own rules, reported by path
        pb.error(e.split(" ")[0], e)
    return l0_profile.normalise_profile(p) if not pb.errors else p


def _names(v, path, tax: Taxonomy, pb: Problems) -> list[str]:
    out = []
    for i, item in enumerate(_list(v, path, pb)):
        name = tax.canon(_text(item, f"{path}[{i}]", pb))
        if name and name not in out:
            out.append(name)
    return out


def _skills(v, tax: Taxonomy, pb: Problems) -> list[dict]:
    best: dict[str, str] = {}
    for i, item in enumerate(_list(v, "skills", pb)):
        path = f"skills[{i}]"
        if isinstance(item, str):
            name, _, lvl = item.partition(":")
            lvl = lvl.strip().lower() or "comfortable"
        elif isinstance(item, dict):
            name, lvl = _text(item.get("name"), f"{path}.name", pb), _text(item.get("level"), f"{path}.level", pb).lower() or "comfortable"
        else:
            pb.error(path, "must be a skill name or {\"name\": ..., \"level\": ...}")
            continue
        if lvl not in l0_profile.SKILL_LEVELS:
            pb.error(f"{path}.level", f"{lvl!r} is not allowed. Use one of: {', '.join(l0_profile.SKILL_LEVELS)}")
            continue
        name = tax.canon(name.strip())
        if not name:
            continue
        if _K(name) not in tax._canon:
            pb.warn(path, f"{name!r} is not in JobScout's skill list; it only matches postings that spell it exactly")
        if name not in best or _SKILL_RANK[lvl] > _SKILL_RANK[best[name]]:
            best[name] = lvl
    return [{"name": n, "level": lv} for n, lv in best.items()]


def _projects(v, tax: Taxonomy, pb: Problems) -> list[dict]:
    out = []
    for i, item in enumerate(_list(v, "projects", pb)):
        path = f"projects[{i}]"
        if not isinstance(item, dict):
            pb.error(path, "must be {\"name\": ..., \"skills\": [...], \"url\": ...}")
            continue
        name = _text(item.get("name"), f"{path}.name", pb)
        if not name:
            pb.warn(path, "a project without a name was skipped")
            continue
        url = _text(item.get("url"), f"{path}.url", pb)
        if url and not url.lower().startswith(("http://", "https://")):
            pb.warn(f"{path}.url", "should start with https://")
        out.append({"name": name, "skills": _names(item.get("skills"), f"{path}.skills", tax, pb), "url": url})
    return out


def _switcher(data: dict, p: dict, mode: str, tax: Taxonomy, pb: Problems) -> None:
    sw_in = _section(data, "switcher", pb)
    if mode != "switcher":
        if sw_in:
            pb.warn("switcher", "ignored because mode is \"fresher\"")
        return
    sw = p["switcher"]
    sw["years_experience"] = _num(sw_in.get("years_experience"), "switcher.years_experience", pb, cast=float, lo=0, hi=60)
    if not sw["years_experience"]:
        pb.error("switcher.years_experience", "is required in switcher mode (a number above 0)")
    lvl = _text(sw_in.get("level"), "switcher.level", pb).lower()
    if lvl not in LEVELS:
        pb.error("switcher.level", f"must be one of: {', '.join(LEVELS)} (got {lvl!r})")
    sw["level"] = lvl or sw["level"]
    depth = {}
    raw = sw_in.get("skills_depth") or {}
    if isinstance(raw, dict):
        for k, val in raw.items():
            n = _num(val, f"switcher.skills_depth.{k}", pb, lo=1, hi=5)
            if n:
                depth[tax.canon(str(k))] = n
    elif raw:
        pb.error("switcher.skills_depth", "must be an object like {\"Python\": 4, \"AWS\": 2} (1 = basic, 5 = expert)")
    if not depth:                                     # derive from the skill levels you gave
        depth = {s["name"]: {"project": 4, "comfortable": 3, "learning": 2}[s["level"]] for s in p["skills"]}
        if depth:
            pb.warn("switcher.skills_depth", "not given, so it was worked out from your skill levels (project 4, comfortable 3, learning 2)")
    sw["skills_depth"] = depth
    ctc = sw_in.get("current_ctc") or {}
    if isinstance(ctc, dict):
        sw["current_ctc"] = {k: _num(ctc.get(k), f"switcher.current_ctc.{k}", pb, lo=0, hi=100_000_000, hint=" (rupees per year)")
                             for k in ("fixed", "variable", "esop")}
    sw["expected_ctc_annual"] = _num(sw_in.get("expected_ctc_annual"), "switcher.expected_ctc_annual", pb, lo=0, hi=100_000_000,
                                     hint=" (rupees per year)")
    if sw["expected_ctc_annual"] is None:
        pb.warn("switcher.expected_ctc_annual", "not given: pay cannot be used to filter roles")
    nd = _num(sw_in.get("notice_days"), "switcher.notice_days", pb, lo=0, hi=365)
    sw["notice_days"] = 60 if nd is None else nd
    sw["buyout_possible"] = _bool(sw_in.get("buyout_possible"), "switcher.buyout_possible", pb)
    sw["current_employer"] = _text(sw_in.get("current_employer"), "switcher.current_employer", pb)
    sw["employer_blocklist"] = [_text(c, f"switcher.employer_blocklist[{i}]", pb)
                                for i, c in enumerate(_list(sw_in.get("employer_blocklist"), "switcher.employer_blocklist", pb)) if str(c).strip()]
    sw["discreet"] = _bool(sw_in.get("discreet"), "switcher.discreet", pb)


# ------------------------------------------------------------------ the AI prompt (generated from the same vocabularies)
EXAMPLE = {
    "mode": "fresher",
    "education": {"degree": "BE/BTech", "stream": "Computer Engineering", "graduation_year": 2026, "cgpa": 7.8, "backlogs": 0},
    "experience": {"internship_months": 2, "work_months": 0},
    "targets": {"role_families": ["backend", "fullstack", "qa"]},
    "skills": [{"name": "Python", "level": "project"}, {"name": "Django", "level": "project"},
               {"name": "SQL", "level": "comfortable"}, {"name": "React", "level": "learning"}],
    "grow_into": ["Docker", "AWS"],
    "projects": [{"name": "Library Manager", "skills": ["Python", "Django", "SQL"], "url": "https://github.com/yourname/library-manager"}],
    "github": "yourname",
    "certifications": [],
    "location": {"home_city": "Ahmedabad", "accepted_cities": ["Gandhinagar", "Vadodara"], "include_hubs": True},
    "relocation": {"willing": False, "conditions": ""},
    "pay": {"min_stipend_monthly": 10000, "min_ctc_annual": 240000, "learning_over_pay": False},
    "bond": {"max_months": 0},
    "company_types": ["product", "startup"],
    "deal_breakers": ["night_shift", "us_hours", "contract_only"],
    "remote": {"opt_in": False},
    "blocklist": [],
}
SWITCHER_EXAMPLE = {
    "mode": "switcher",
    "switcher": {"years_experience": 4, "level": "mid", "skills_depth": {"Python": 4, "Django": 4, "AWS": 2},
                 "current_ctc": {"fixed": 1400000, "variable": 100000, "esop": None}, "expected_ctc_annual": 1800000,
                 "notice_days": 60, "buyout_possible": False, "current_employer": "Current Company Pvt Ltd",
                 "employer_blocklist": ["Its Biggest Client"], "discreet": True},
}


def build_prompt() -> str:
    return f"""You are helping me set up JobScout, a free job finder that runs on my own computer and ranks jobs for software people in India. Your job: interview me, then give me ONE JSON profile that JobScout can import.

HOW TO WORK
1. If I paste my resume, CV or LinkedIn text, read it first and fill in everything you can from it. Then ask me ONLY about what is missing or unclear.
2. Ask in small groups (3 to 5 questions at a time) and wait for my answers before the next group. Never ask everything at once. Use plain, friendly language.
3. Never invent or assume details. If I skip or do not know something, leave that field out.
4. When you have everything, show a short plain-words summary and ask "Anything to change?". After I confirm, output the final JSON.

WHAT TO ASK ME (everything JobScout can use)
A. Mode: am I a fresher (0 to 6 months of full-time experience) or an experienced person switching companies?
B. Education: degree ({', '.join(l0_profile.DEGREES)}), stream, graduation year, CGPA out of 10, active backlogs.
C. Experience: internship months and full-time work months (fresher). For a switcher: years of experience and my level ({', '.join(LEVELS)}).
D. Skills: every skill I can honestly claim, each with a level: "project" (I built something with it), "comfortable", or "learning". Also skills I want to grow into. For a switcher also a depth from 1 (basic) to 5 (expert) per skill.
E. Kinds of role I want, any of: {', '.join(l0_profile.ROLE_FAMILIES)}.
F. Projects: name, the skills used, a link.
G. Where: my home city, other cities I would accept, whether I would relocate (and on what conditions), whether to also show big hubs like Bengaluru, Pune and Hyderabad (they rank lower), and whether to show fully remote roles (warn me that many remote fresher offers are fake or ask for money).
H. Money and terms: the lowest stipend per month and lowest salary per year I would accept, or whether learning matters more than pay right now; the longest bond I would accept in months (0 = none).
I. Preferences: company types ({', '.join(l0_profile.COMPANY_TYPES)}); deal-breakers ({', '.join(l0_profile.DEAL_BREAKERS)}); companies I never want to see.
J. Switchers only: current salary (fixed, variable, ESOP) and expected salary per year, notice period in days, whether my employer could accept a buyout, my current employer, clients or companies to block, and whether to use discreet mode (no report files, neutral screen title).
K. Optional (saved, not used for scoring yet): GitHub username, certifications.
Do not ask for or include my phone number, email, address or date of birth.

RULES FOR THE JSON
- Output exactly ONE JSON object in ONE code block, and nothing after it. Valid JSON: double quotes, no comments, no trailing commas.
- Use only these field names. Leave out anything I did not answer.
- Numbers are plain numbers: no rupee sign, no commas, no "LPA", no "k". Write 3 LPA as 300000 and Rs 15,000 a month as 15000.
- "mode": "fresher" or "switcher".
- "education": degree, stream, graduation_year (e.g. 2026), cgpa (0 to 10), backlogs.
- "experience": internship_months, work_months.
- "targets": {{"role_families": [...]}} using only: {', '.join(l0_profile.ROLE_FAMILIES)}.
- "skills": list of {{"name": "Python", "level": "project"}}; level is one of {', '.join(l0_profile.SKILL_LEVELS)}.
- "grow_into": list of skill names. "projects": list of {{"name", "skills": [...], "url"}}. "github": username only. "certifications": list of text.
- "location": {{"home_city", "accepted_cities": [...], "include_hubs": true/false}}. Use main city names (Ahmedabad, Vadodara, Surat, Indore, Jaipur, Pune, Bengaluru, ...).
- "relocation": {{"willing": true/false, "conditions": "text"}}.
- "pay": {{"min_stipend_monthly": rupees, "min_ctc_annual": rupees, "learning_over_pay": true/false}}.
- "bond": {{"max_months": number}}.
- "company_types": only from {', '.join(l0_profile.COMPANY_TYPES)}. "deal_breakers": only from {', '.join(l0_profile.DEAL_BREAKERS)}.
- "remote": {{"opt_in": true/false}}. "blocklist": list of company names.
- Switchers also add "switcher": {{"years_experience", "level" (one of {', '.join(LEVELS)}), "skills_depth": {{"Python": 4}}, "current_ctc": {{"fixed", "variable", "esop"}}, "expected_ctc_annual", "notice_days", "buyout_possible", "current_employer", "employer_blocklist": [...], "discreet": true/false}}.

EXAMPLE (a fresher; replace every value with MY answers)
{json.dumps(EXAMPLE, indent=2, ensure_ascii=False)}

EXAMPLE of the extra part for a switcher
{json.dumps(SWITCHER_EXAMPLE, indent=2, ensure_ascii=False)}

I will paste your JSON into JobScout, which runs on my own computer. Start now: ask me your first group of questions (or, if I attached my resume, tell me what you found and ask only about what is missing).
"""
