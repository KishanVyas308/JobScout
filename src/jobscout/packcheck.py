"""Contributor tooling: validate city packs, company CSVs and the taxonomy before they are merged."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import yaml

from .packs import COMPANY_FIELDS, _norm, skill_key
from .sources import ADAPTERS

TYPES = {"product", "startup", "gcc", "mnc", "service", "local_software_house", "unknown", ""}
PRIORITIES = {"watch", "normal", "quiet", ""}
FEEDS = {"remotive", "remoteok"}
PRIVATE_LOOKING = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}|\+?\d[\d -]{8,}\d")


def check_cities(path: Path, seen_names: dict, seen_alias: dict) -> list[str]:
    errs = []
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        return [f"{path.name}: invalid YAML ({e})"]
    for i, c in enumerate(data.get("cities", [])):
        where = f"{path.name} city #{i + 1}"
        if not isinstance(c, dict) or not c.get("name"):
            errs.append(f"{where}: needs a name")
            continue
        n = c["name"]
        if not c.get("state"):
            errs.append(f"{where} ({n}): needs a state")
        if n in seen_names:
            errs.append(f"{where} ({n}): name already defined in {seen_names[n]}")
        seen_names[n] = path.name
        for a in [n, *(c.get("aliases") or [])]:
            k = _norm(a)
            if k in seen_alias and seen_alias[k] != n:
                errs.append(f"{where} ({n}): alias {a!r} also belongs to {seen_alias[k]}")
            seen_alias[k] = n
        for m in c.get("micro_markets") or []:
            if not isinstance(m, dict) or not m.get("name"):
                errs.append(f"{where} ({n}): micro_market needs a name")
        if "rent" in str(c).lower():
            errs.append(f"{where} ({n}): rent/price data is not accepted without a cited source")
    return errs


def check_companies(path: Path) -> list[str]:
    errs, names = [], set()
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")]
    if not lines:
        return []
    header = [h.strip() for h in lines[0].split(",")]
    if header != COMPANY_FIELDS:
        return [f"{path.name}: header must be exactly {','.join(COMPANY_FIELDS)}"]
    import csv
    for n, r in enumerate(csv.DictReader(lines), 2):
        r = {k: (v or "").strip() for k, v in r.items()}
        w = f"{path.name} row {n} ({r.get('name') or '?'})"
        if not r["name"]:
            errs.append(f"{w}: name required")
        if r["name"].lower() in names:
            errs.append(f"{w}: duplicate name")
        names.add(r["name"].lower())
        if r["ats"] in FEEDS:
            errs.append(f"{w}: feeds are enabled with `jobscout feed enable`, not listed as companies")
        elif r["ats"] and r["ats"] not in ADAPTERS:
            errs.append(f"{w}: unknown ats {r['ats']!r}")
        if r["ats"] in ("greenhouse", "lever", "ashby") and not r["ats_token"]:
            errs.append(f"{w}: {r['ats']} needs ats_token")
        if r["ats"] == "careers" and not r["careers_url"]:
            errs.append(f"{w}: careers needs careers_url")
        for f in ("website", "careers_url"):
            if r[f] and urlparse(r[f]).scheme not in ("http", "https"):
                errs.append(f"{w}: {f} must be http(s)")
        if r["type"] not in TYPES:
            errs.append(f"{w}: type {r['type']!r} not one of {sorted(TYPES - {''})}")
        if r["priority"] not in PRIORITIES:
            errs.append(f"{w}: priority must be watch, normal or quiet")
        if any(PRIVATE_LOOKING.search(r[f]) for f in ("name", "city", "website")):
            errs.append(f"{w}: looks like it contains an email or phone number; packs never carry contact details")
    return errs


def _load(path: Path):
    try:
        return yaml.safe_load(path.read_text()) or {}, None
    except yaml.YAMLError as e:
        return None, f"{path.name}: invalid YAML ({str(e).splitlines()[0] if str(e) else e})"


def check_taxonomy(path: Path) -> list[str]:
    errs, seen = [], {}
    data, err = _load(path)
    if err:
        return [err]
    for name, meta in (data.get("skills") or {}).items():
        for a in [name, *((meta or {}).get("aliases") or [])]:
            k = skill_key(str(a))
            if k in seen and seen[k] != name:
                errs.append(f"taxonomy: alias {a!r} used by both {seen[k]} and {name}")
            seen[k] = name
    for r in data.get("role_families") or []:
        for kw in r["keywords"]:
            try:
                re.compile(kw)
            except re.error as e:
                errs.append(f"taxonomy: bad regex {kw!r} in {r['family']}: {e}")
    return errs


def check_ideas(path: Path, skills: set[str]) -> list[str]:
    errs = []
    data, err = _load(path)
    if err:
        return [err]
    for k, v in (data.get("projects") or {}).items():
        for f in ("title", "week1", "week2", "deliverable", "interview_line"):
            if not v.get(f):
                errs.append(f"project_ideas: {k} missing {f}")
        if k not in skills:
            errs.append(f"project_ideas: {k!r} is not a taxonomy skill")
    return errs


def check(paths: list[Path]) -> list[str]:
    errs: list[str] = []
    names: dict = {}
    alias: dict = {}
    skills: set[str] = set()
    tax = [p for p in paths if p.name == "skills.yaml"]
    if tax:
        d, _ = _load(tax[0])
        skills = set((d or {}).get("skills", {}))
    for p in sorted(paths):
        if p.name == "skills.yaml":
            errs += check_taxonomy(p)
        elif p.name == "project_ideas.yaml":
            errs += check_ideas(p, skills)
        elif p.suffix == ".yaml":
            errs += check_cities(p, names, alias)
        elif p.suffix == ".csv":
            errs += check_companies(p)
    return errs
