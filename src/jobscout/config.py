"""Paths, defaults and config loading. Nothing here talks to the network."""
from __future__ import annotations

import copy
import os
from datetime import datetime, timezone
from pathlib import Path

import yaml

USER_AGENT = (
    "JobScout/0.1 (+https://github.com/KishanVyas308/JobScout; "
    "personal job-search tool; honours robots.txt)"
)

DEFAULTS: dict = {
    "network": {
        "extra_hosts": [],          # hosts you explicitly allow (e.g. a careers site)
        "min_interval_s": 1.0,      # polite gap between requests to one host
        "timeout_s": 20,
        "retries": 2,
        "cache_ttl_hours": 20,
    },
    "scheduler": {
        "daily_budget": 150,
        "per_company_timeout_s": 60,
        "breaker_threshold": 3,     # consecutive failures before a company is paused
        "breaker_pause_days": 3,    # doubles for each further failure, capped at 30
        "intervals_days": {"watch": 1, "normal": 7, "quiet": 30},
    },
    "suppression": {
        "applied_company_mode": "days",   # days | role | forever
        "applied_company_days": 90,
        "reappear_after_days": 7,
        "followup_days": 6,
    },
    "filters": {
        "software_only": True,             # hide sales/ops/finance roles; set false to see everything
        "fresher_max_exp_years": 1.0,
        "switcher_stretch_years": 2.0,     # a role may ask this many years more than you have
        "switcher_pay_tolerance": 0.9,     # stated pay must reach this share of your expected CTC
    },
    "feedback": {"enabled": True},
    "scoring": {
        "min_score": 40,
        "strong_score": 80,
        "today_limit": 15,
        "weights_fresher": {
            "skills": 25,
            "fresher_friendly": 20,
            "city": 15,
            "learning": 15,
            "pay": 10,
            "terms": 10,
            "freshness": 5,
        },
        "weights_switcher": {              # depth, level, pay and notice fit matter most
            "skills": 30, "level": 20, "pay": 20, "notice": 10, "city": 10, "terms": 5, "freshness": 5,
        },
    },
}


def deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def home_dir(override: str | os.PathLike | None = None) -> Path:
    """Where the user's private data lives (database, profile, cache, digests)."""
    if override:
        p = Path(override)
    elif os.environ.get("JOBSCOUT_HOME"):
        p = Path(os.environ["JOBSCOUT_HOME"])
    else:
        p = Path.home() / ".jobscout"
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_config(home: Path) -> dict:
    f = home / "config.yaml"
    user = yaml.safe_load(f.read_text()) if f.exists() else {}
    return deep_merge(DEFAULTS, user or {})


def data_dir() -> Path:
    """Locate bundled packs/fixtures: inside the wheel, or the repo root in a checkout."""
    here = Path(__file__).resolve().parent
    for cand in (here / "_data", here.parents[1]):
        if (cand / "packs").is_dir():
            return cand
    raise FileNotFoundError("bundled packs/ directory not found")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
