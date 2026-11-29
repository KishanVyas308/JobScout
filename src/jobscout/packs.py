"""Loaders for bundled packs: cities, skill taxonomy, company CSVs."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import data_dir


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


# ---------------------------------------------------------------- cities
def skill_key(s: str) -> str:
    """Like _norm, but keeps + # . so that C, C++, C# and .NET stay distinct skills."""
    return re.sub(r"[^a-z0-9+#.]+", " ", (s or "").lower()).strip()


@dataclass
class CityDB:
    cities: dict[str, dict] = field(default_factory=dict)     # canonical name -> record
    alias: dict[str, str] = field(default_factory=dict)       # normalised alias -> canonical
    micro: dict[str, tuple[str, str]] = field(default_factory=dict)  # alias -> (city, micro name)

    @classmethod
    def load(cls, extra_dir: Path | None = None) -> "CityDB":
        db = cls()
        dirs = [data_dir() / "packs" / "cities"] + ([extra_dir] if extra_dir else [])
        for d in dirs:
            for f in sorted(Path(d).glob("*.yaml")):
                for rec in (yaml.safe_load(f.read_text()) or {}).get("cities", []):
                    db.add(rec)
        return db

    def add(self, rec: dict) -> None:
        name = rec["name"]
        self.cities[name] = rec
        for a in [name, *rec.get("aliases", [])]:
            self.alias[_norm(a)] = name
        for mm in rec.get("micro_markets", []):
            for a in [mm["name"], *mm.get("aliases", [])]:
                self.micro[_norm(a)] = (name, mm["name"])

    def resolve(self, raw: str) -> dict:
        """'Bengaluru / Pune / Hyderabad', 'SG Highway, Ahmedabad, Gujarat' -> cities, micro-markets, remote flag."""
        text = raw or ""
        remote = bool(re.search(r"\b(remote|work from home|wfh|anywhere)\b", text, re.I))
        parts = [p for p in re.split(r"[/|;,]|\bor\b|\band\b|\s+-\s+|\(|\)", text, flags=re.I) if p.strip()]
        found: list[str] = []
        micro: list[str] = []
        for p in parts:
            k = _norm(p)
            if not k:
                continue
            if k in self.micro:
                c, m = self.micro[k]
                micro.append(m)
                if c not in found:
                    found.append(c)
            elif k in self.alias:
                c = self.alias[k]
                if c not in found:
                    found.append(c)
            else:
                # tolerate decorations such as "Ahmedabad Gujarat India" or "Pune - Hybrid"
                for tok_alias, c in self.alias.items():
                    if len(tok_alias) >= 4 and re.search(rf"\b{re.escape(tok_alias)}\b", k):
                        if c not in found:
                            found.append(c)
        return {"cities": found, "micro_markets": micro, "remote": remote}

    def cluster_of(self, city: str) -> str | None:
        rec = self.cities.get(city)
        return rec.get("cluster") if rec else None

    def is_hub(self, city: str) -> bool:
        rec = self.cities.get(city)
        return bool(rec and rec.get("hub"))

    def tier(self, city: str, profile: dict) -> str | None:
        """A = home + commute cluster, B = accepted, C = hubs if relocation is accepted."""
        loc = profile.get("location", {})
        home = self.resolve(loc.get("home_city", ""))["cities"]
        home_city = home[0] if home else loc.get("home_city", "")
        if city == home_city:
            return "A"
        hc = self.cluster_of(home_city)
        if hc and self.cluster_of(city) == hc:
            return "A"
        accepted = {c for a in loc.get("accepted_cities", []) for c in self.resolve(a)["cities"]}
        if city in accepted:
            return "B"
        if loc.get("include_hubs", True) and self.is_hub(city):
            return "C"
        return None


# ---------------------------------------------------------------- taxonomy
AMBIGUOUS_NAMES = {"Go", "C", "Express"}


@dataclass
class Taxonomy:
    skills: dict[str, dict]
    role_rules: list[tuple[str, list[str]]]
    _alias_re: list[tuple[str, re.Pattern]] = field(default_factory=list)
    _canon: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Taxonomy":
        raw = yaml.safe_load((data_dir() / "packs" / "taxonomy" / "skills.yaml").read_text())
        t = cls(raw["skills"], [(r["family"], r["keywords"]) for r in raw["role_families"]])
        for name, meta in t.skills.items():
            aliases = {name, *(meta or {}).get("aliases", [])}
            for a in aliases:
                t._canon[skill_key(a)] = name
            if name in AMBIGUOUS_NAMES:      # plain English words: only match via explicit aliases
                aliases.discard(name)
            alts = "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
            t._alias_re.append(
                (name, re.compile(rf"(?<![A-Za-z0-9+#.]){'(?:' + alts + ')'}(?![A-Za-z0-9+#])", re.I))
            )
        return t

    def canon(self, name: str) -> str:
        return self._canon.get(skill_key(name), name.strip())

    def extract(self, text: str) -> list[str]:
        return [name for name, rx in self._alias_re if rx.search(text)]

    def role_family(self, title: str) -> str:
        t = (title or "").lower()
        for fam, kws in self.role_rules:
            if any(re.search(k, t) for k in kws):
                return fam
        return "other"


# ---------------------------------------------------------------- companies
COMPANY_FIELDS = ["name", "website", "careers_url", "ats", "ats_token", "city", "type", "priority"]


def read_company_csv(path: Path) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        lines = (ln for ln in f if ln.strip() and not ln.lstrip().startswith("#"))
        for r in csv.DictReader(lines):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if r.get("name"):
                rows.append(r)
    return rows
