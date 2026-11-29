"""`jobscout demo`: load the synthetic profile and company pack, and prime the local cache with bundled fixtures.

Nothing here touches the network. The fixtures are synthetic and shaped like the public ATS responses.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from .config import data_dir
from .net import Fetcher
from .packs import read_company_csv
from .sources import ADAPTERS


def demo_companies() -> list[dict]:
    return read_company_csv(data_dir() / "packs" / "companies" / "demo_gujarat.csv")


def prime_cache(cache_dir: Path, day: int = 1) -> int:
    fx = data_dir() / "fixtures" / "demo" / f"day{day}"
    n = 0
    f = Fetcher(cache_dir, allowed_hosts=set(), offline=True)
    for c in demo_companies():
        adapter = ADAPTERS[c["ats"]]
        ext = "html" if c["ats"] == "careers" else "json"
        path = fx / f"{c['ats']}_{c['ats_token']}.{ext}"
        if path.exists():
            f.write_cache(adapter.url(c), 200, path.read_text())
            n += 1
    return n


def install_profile(home: Path, force: bool = False, mode: str = "fresher") -> Path:
    dest = home / "profile.yaml"
    if force or not dest.exists():
        src = "profile.switcher.yaml" if mode == "switcher" else "profile.demo.yaml"
        shutil.copy(data_dir() / "fixtures" / "demo" / src, dest)
        dest.chmod(0o600)
    return dest
