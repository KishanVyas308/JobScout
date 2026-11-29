from __future__ import annotations

from datetime import datetime, timezone

import pytest

from jobscout import demo as demo_mod
from jobscout.config import DEFAULTS, deep_merge
from jobscout.db import connect
from jobscout.layers import l0_profile
from jobscout.net import Fetcher
from jobscout.packs import CityDB, Taxonomy
from jobscout.scheduler import runner

T0 = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def cfg():
    return deep_merge(DEFAULTS, {"network": {"min_interval_s": 0}})


@pytest.fixture
def cities():
    return CityDB.load()


@pytest.fixture
def tax():
    return Taxonomy.load()


@pytest.fixture
def profile(tmp_path):
    from jobscout.config import data_dir
    return l0_profile.load_profile(data_dir() / "fixtures" / "demo" / "profile.demo.yaml")


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "t.db")


@pytest.fixture
def demo_env(tmp_path, conn, cfg):
    """A database with the synthetic demo companies and a primed offline cache (day 1)."""
    from jobscout.cli import upsert_company
    for c in demo_mod.demo_companies():
        upsert_company(conn, c, "demo")
    demo_mod.prime_cache(tmp_path / "cache", day=1)
    return tmp_path, conn


def offline_fetcher(cache_dir, conn, cfg):
    return Fetcher(cache_dir, runner.allowed_hosts(conn, cfg), offline=True, min_interval=0)


@pytest.fixture(autouse=True)
def never_touch_the_real_home(monkeypatch, tmp_path_factory):
    """Tests must not create or modify ~/.jobscout. Any code that falls back to the default home gets a throwaway folder."""
    monkeypatch.setenv("JOBSCOUT_HOME", str(tmp_path_factory.mktemp("jobscout_default_home")))


@pytest.fixture(autouse=True)
def updater_never_touches_the_real_checkout(monkeypatch):
    """Tests run inside a real git clone. `jobscout update` must never be able to fetch, merge or reset THIS repository
    from a test: by default there is no repo to update. Updater tests pass a throwaway clone explicitly."""
    monkeypatch.setattr("jobscout.updater.repo_root", lambda: None)
