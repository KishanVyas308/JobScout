"""Opt-in updates, tested with REAL git repositories in temp folders (never this checkout) and a fake GitHub."""
from __future__ import annotations

import io
import json
import re
import subprocess
import urllib.error
from datetime import timedelta
from pathlib import Path

import pytest

from jobscout import updater
from jobscout.cli import main
from jobscout.dashboard.app import create_app
from jobscout.db import connect
from jobscout.net import Fetcher

from conftest import T0

BASE = 'name = "x"\nversion = "1.0.0"\n[project]\nname = "x"\ndependencies = ["pyyaml>=6"]\n'
NEW_DEPS = 'name = "x"\nversion = "1.0.0"\n[project]\nname = "x"\ndependencies = ["pyyaml>=6", "somenewlib>=1"]\n'
ANY = lambda url: True        # tests use local paths as the "origin"


def sh(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name, text, msg):
    (Path(repo) / name).write_text(text)
    sh(repo, "add", "-A")
    sh(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)
    return sh(repo, "rev-parse", "HEAD")


class World:
    """origin.git  <- pub (the maintainer)  and  user (someone who cloned at v98.0.0)."""

    def __init__(self, tmp: Path):
        self.origin, self.pub, self.user = tmp / "origin.git", tmp / "pub", tmp / "user"
        sh(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        sh(tmp, "clone", "-q", str(self.origin), str(self.pub))
        commit(self.pub, "pyproject.toml", BASE, "first")
        commit(self.pub, "app.py", "v1", "app v1")
        sh(self.pub, "tag", "v98.0.0")
        sh(self.pub, "push", "-q", "origin", "main", "--tags")
        sh(tmp, "clone", "-q", str(self.origin), str(self.user))
        self.v98 = sh(self.user, "rev-parse", "HEAD")

    def release(self, tag="v99.0.0", *, deps=False, then_untagged=True):
        commit(self.pub, "app.py", f"release {tag}", f"release {tag}")
        if deps:
            commit(self.pub, "pyproject.toml", NEW_DEPS, "adds a dependency")
        self.tagged = sh(self.pub, "rev-parse", "HEAD")
        sh(self.pub, "tag", tag)
        if then_untagged:
            commit(self.pub, "app.py", "unreleased work after the tag", "work in progress")
        sh(self.pub, "push", "-q", "origin", "main", "--tags")
        return self.tagged

    def head(self):
        return sh(self.user, "rev-parse", "HEAD")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def db(tmp_path):
    return connect(tmp_path / "u.db")


# ---------------------------------------------------------------- versions and the official-origin rule
@pytest.mark.parametrize("a,b,newer", [("v1.2.3", "1.2.2", True), ("0.8.0", "0.7.9", True), ("v0.8.0", "0.8.0", False),
                                       ("0.7.0", "0.8.0", False), ("v1.0.0", "0.99.99", True), ("latest", "0.1.0", False), ("v1.2", "0.1.0", False)])
def test_version_comparison(a, b, newer):
    assert updater.is_newer(a, b) is newer


@pytest.mark.parametrize("url,ok", [
    ("https://github.com/KishanVyas308/JobScout", True), ("https://github.com/KishanVyas308/JobScout.git", True),
    ("git@github.com:KishanVyas308/JobScout.git", True), ("https://github.com/kishanvyas308/jobscout", True),
    ("https://github.com/someone-else/JobScout.git", False), ("https://github.com/KishanVyas308/JobScout-fork", False),
    ("https://github.com.evil.example/KishanVyas308/JobScout", False), ("http://github.com/KishanVyas308/JobScout", False),
    ("/tmp/some/local/clone", False), ("", False),
])
def test_only_the_official_repository_counts(url, ok):
    assert updater.official_origin(url) is ok


# ---------------------------------------------------------------- fake GitHub
class Opener:
    def __init__(self, body=None, error=None, status=200):
        self.body, self.error, self.status, self.calls = body, error, status, []

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        if self.error:
            raise self.error
        outer = self

        class R:
            status = outer.status
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s, n=-1): return outer.body.encode()
        return R()


def release_json(tag="v99.0.0", published="2026-11-20T10:00:00Z", **kw):
    return json.dumps({"tag_name": tag, "html_url": f"https://github.com/KishanVyas308/JobScout/releases/tag/{tag}",
                       "body": "Notes", "published_at": published, **kw})


def fake_fetcher(tmp_path, opener):
    return Fetcher(tmp_path / "c", set(updater.UPDATE_HOSTS), opener=opener, min_interval=0, sleep=lambda s: None, cache_ttl_hours=0, retries=0)


def test_fetch_latest_parses_a_release_and_sends_nothing_identifying(tmp_path):
    op = Opener(release_json())
    rel = updater.fetch_latest(fake_fetcher(tmp_path, op))
    assert rel.tag == "v99.0.0" and rel.url.endswith("/tag/v99.0.0") and rel.notes == "Notes"
    req = op.calls[0]
    assert req.full_url == updater.API_URL and req.full_url.startswith("https://api.github.com/")
    assert {k.lower() for k in req.headers} <= {"user-agent", "accept"}


@pytest.mark.parametrize("opener,needle", [
    (Opener(release_json(tag="nightly")), "unexpected tag"),
    (Opener("<html>rate limited</html>"), "not JSON"),
    (Opener(error=urllib.error.URLError("down")), "could not reach GitHub"),
    (Opener(error=urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b""))), "could not reach GitHub"),
])
def test_fetch_latest_failures_are_explained(tmp_path, opener, needle):
    with pytest.raises(updater.UpdateError, match=needle):
        updater.fetch_latest(fake_fetcher(tmp_path, opener))


# ---------------------------------------------------------------- off by default, once a day, failures not hammered
def test_off_is_the_default_and_contacts_nobody(tmp_path, db):
    op = Opener(release_json())
    assert updater.get_mode(db) == "off"
    st = updater.check(db, tmp_path, T0, fetcher=fake_fetcher(tmp_path, op))
    assert op.calls == [] and st["mode"] == "off" and st["latest"] is None
    assert updater.auto_update(db, tmp_path, T0, fetcher=fake_fetcher(tmp_path, op))["action"] == "none" and op.calls == []


def test_a_check_you_ask_for_works_even_when_off_and_is_remembered(tmp_path, db):
    op = Opener(release_json())
    st = updater.check(db, tmp_path, T0, force=True, fetcher=fake_fetcher(tmp_path, op))
    assert len(op.calls) == 1 and st["newer"] and st["latest"]["tag"] == "v99.0.0" and st["mode"] == "off"
    assert updater.status(db)["latest"]["tag"] == "v99.0.0"                     # stored; the banner needs no network


def test_notify_mode_checks_at_most_once_a_day(tmp_path, db):
    updater.set_mode(db, "notify")
    op = Opener(release_json())
    f = fake_fetcher(tmp_path, op)
    updater.check(db, tmp_path, T0, fetcher=f)
    updater.check(db, tmp_path, T0 + timedelta(hours=3), fetcher=f)
    assert len(op.calls) == 1
    updater.check(db, tmp_path, T0 + timedelta(hours=25), fetcher=f)
    assert len(op.calls) == 2


def test_a_failed_check_is_recorded_and_not_retried_every_launch(tmp_path, db):
    updater.set_mode(db, "notify")
    op = Opener(error=urllib.error.URLError("offline"))
    f = fake_fetcher(tmp_path, op)
    st = updater.check(db, tmp_path, T0, fetcher=f)
    assert "could not reach GitHub" in st["error"] and not st["newer"]
    updater.check(db, tmp_path, T0 + timedelta(hours=1), fetcher=f)
    assert len(op.calls) == 1


def test_mode_must_be_valid(db):
    with pytest.raises(ValueError):
        updater.set_mode(db, "yolo")
    updater.set_mode(db, "auto")
    assert updater.get_mode(db) == "auto"


# ---------------------------------------------------------------- applying an update with real git
def test_update_goes_to_the_tagged_release_not_the_branch_tip(world, db):
    tagged = world.release()
    sh(world.user, "fetch", "-q", "--tags")                                     # the user's clone has not merged anything yet
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    res = updater.update_now(db, T0, repo=world.user, origin_ok=ANY)
    assert res["ok"], res
    assert world.head() == tagged != sh(world.pub, "rev-parse", "HEAD")          # the unreleased commit after the tag was NOT taken
    assert (world.user / "app.py").read_text() == "release v99.0.0"
    assert "Restart" in res["message"] and res["needs_pip"] is False
    assert updater.status(db)["applied"]["to"] == "v99.0.0"


def test_refuses_with_local_edits_and_changes_nothing(world):
    world.release()
    (world.user / "app.py").write_text("my own edit")
    res = updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)
    assert not res["ok"] and "local changes" in res["message"]
    assert world.head() == world.v98 and (world.user / "app.py").read_text() == "my own edit"


def test_untracked_files_do_not_block_an_update(world):
    world.release()
    (world.user / "notes.txt").write_text("mine")
    assert updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)["ok"]
    assert (world.user / "notes.txt").read_text() == "mine"


def test_refuses_when_local_history_has_diverged(world):
    mine = commit(world.user, "mine.txt", "my own commit", "local work")
    world.release()
    res = updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)
    assert not res["ok"] and "cannot be fast-forwarded" in res["message"] and world.head() == mine


def test_refuses_on_another_branch(world):
    world.release()
    sh(world.user, "switch", "-q", "-c", "feature")
    res = updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)
    assert not res["ok"] and "not main" in res["message"]


def test_refuses_an_unofficial_origin_by_default(world):
    world.release()
    res = updater.apply_update(world.user, "v99.0.0")                          # default rule: the real GitHub repo only
    assert not res["ok"] and "not the official repository" in res["message"] and world.head() == world.v98


def test_missing_tag_and_unreachable_origin_are_explained(world):
    assert "not in the repository's tags" in updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)["message"]
    sh(world.user, "remote", "set-url", "origin", str(world.user.parent / "nowhere.git"))
    assert "could not download" in updater.apply_update(world.user, "v99.0.0", origin_ok=ANY)["message"]


def test_a_non_git_install_gets_clear_instructions():
    res = updater.apply_update(None, "v99.0.0")
    assert not res["ok"] and "pip install --upgrade git+https://github.com/KishanVyas308/JobScout" in res["message"]


def test_dependency_changes_are_flagged(world, db):
    world.release(deps=True)
    sh(world.user, "fetch", "-q", "--tags")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    res = updater.update_now(db, T0, repo=world.user, origin_ok=ANY)
    assert res["ok"] and res["needs_pip"] and "pip install -e ." in res["message"]


def test_already_current_does_nothing(world, db):
    updater.set_meta(db, "update_latest", json.dumps({"tag": f"v{updater.__version__}"}))
    res = updater.update_now(db, T0, repo=world.user, origin_ok=ANY)
    assert not res["ok"] and "already have the latest" in res["message"]


# ---------------------------------------------------------------- rollback
def test_rollback_returns_to_the_previous_version_once(world, db):
    world.release()
    sh(world.user, "fetch", "-q", "--tags")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    assert updater.update_now(db, T0, repo=world.user, origin_ok=ANY)["ok"]
    res = updater.rollback(db, repo=world.user, origin_ok=ANY)
    assert res["ok"] and world.head() == world.v98
    assert not updater.rollback(db, repo=world.user, origin_ok=ANY)["ok"]        # nothing left to go back to


def test_rollback_refuses_if_you_changed_things_since(world, db):
    world.release()
    sh(world.user, "fetch", "-q", "--tags")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    updater.update_now(db, T0, repo=world.user, origin_ok=ANY)
    mine = commit(world.user, "mine.txt", "later work", "my commit after the update")
    res = updater.rollback(db, repo=world.user, origin_ok=ANY)
    assert not res["ok"] and "could lose work" in res["message"] and world.head() == mine


# ---------------------------------------------------------------- auto mode needs every safety condition
def auto(world, db, tmp_path, *, published, mode="auto"):
    updater.set_mode(db, mode)
    f = fake_fetcher(tmp_path, Opener(release_json(published=published)))
    return updater.auto_update(db, tmp_path, T0, repo=world.user, origin_ok=ANY, fetcher=f)


OLD, FRESH = "2026-11-27T09:00:00Z", "2026-11-29T08:00:00Z"       # T0 is 2026-11-29 09:00 UTC


def test_auto_applies_a_safe_old_enough_release(world, db, tmp_path):
    tagged = world.release()
    r = auto(world, db, tmp_path, published=OLD)
    assert r["action"] == "applied" and world.head() == tagged


def test_auto_waits_a_day_for_a_fresh_release(world, db, tmp_path):
    world.release()
    r = auto(world, db, tmp_path, published=FRESH)
    assert r["action"] == "waiting" and world.head() == world.v98


def test_auto_never_applies_over_local_edits_or_dependency_changes(world, db, tmp_path):
    world.release(deps=True)
    r = auto(world, db, tmp_path, published=OLD)
    assert r["action"] == "blocked" and "dependencies" in r["message"] and world.head() == world.v98
    (world.user / "app.py").write_text("edit")
    db2 = connect(tmp_path / "second.db")
    r2 = auto(world, db2, tmp_path, published=OLD)
    assert r2["action"] == "blocked" and "local changes" in r2["message"]


def test_notify_mode_never_applies(world, db, tmp_path):
    world.release()
    r = auto(world, db, tmp_path, published=OLD, mode="notify")
    assert r["action"] == "notified" and world.head() == world.v98


# ---------------------------------------------------------------- the command line
@pytest.fixture
def home(tmp_path):
    return tmp_path / "h"


def run(home, capsys, *argv):
    code = main(["--home", str(home), "--json", "update", *argv])
    out = capsys.readouterr()
    return code, (json.loads(out.out) if out.out.strip().startswith("{") else out.out), out.err


def test_cli_status_is_offline_and_mode_is_saved(home, capsys, monkeypatch):
    monkeypatch.setattr(updater, "make_fetcher", lambda h: (_ for _ in ()).throw(AssertionError("network touched")))
    code, st, _ = run(home, capsys, "--status")
    assert code == 0 and st["mode"] == "off" and st["latest"] is None
    for mode in ("notify", "auto", "off"):
        code, out, _ = run(home, capsys, "--mode", mode)
        assert code == 0 and out["mode"] == mode
    assert run(home, capsys, "--status")[1]["mode"] == "off"


def test_cli_check_reports_a_newer_release_without_updating(home, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "make_fetcher", lambda h: fake_fetcher(tmp_path, Opener(release_json())))
    code, st, err = run(home, capsys, "--check")
    assert code == 0 and st["newer"] and st["latest"]["tag"] == "v99.0.0" and "because you asked" in err


def test_cli_update_needs_yes_when_not_interactive_and_applies_with_it(home, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "make_fetcher", lambda h: fake_fetcher(tmp_path, Opener(release_json())))
    applied = []
    monkeypatch.setattr(updater, "update_now", lambda conn, now, **k: applied.append(1) or {"ok": True, "message": "Updated to v99.0.0.", "needs_pip": False})
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    code, _, err = run(home, capsys)
    assert code == 0 and applied == [] and "--yes" in err
    code, out, _ = run(home, capsys, "--yes")
    assert code == 0 and applied == [1] and out["update"]["ok"] and out["latest"]["tag"] == "v99.0.0"   # one JSON document, not JSON plus text


def test_cli_check_failure_exits_non_zero_with_a_reason(home, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "make_fetcher", lambda h: fake_fetcher(tmp_path, Opener(error=urllib.error.URLError("offline"))))
    code, st, _ = run(home, capsys, "--check")
    assert code == 2 and "could not reach GitHub" in st["error"]


def test_cli_auto_follows_the_configured_mode(home, capsys, monkeypatch, tmp_path):
    op = Opener(release_json())
    monkeypatch.setattr(updater, "make_fetcher", lambda h: fake_fetcher(tmp_path, op))
    assert run(home, capsys, "--auto")[1]["action"] == "none" and op.calls == []          # off: silent and offline
    run(home, capsys, "--mode", "notify")
    assert run(home, capsys, "--auto")[1]["action"] == "notified" and len(op.calls) == 1


def test_cli_rollback_without_history_is_explained(home, capsys):
    code, r, _ = run(home, capsys, "--rollback")
    assert code == 2 and not r["ok"]


def test_app_start_honours_the_mode_and_never_crashes_on_update_trouble(home, monkeypatch, capsys):
    from jobscout.cli import Ctx, _maybe_update_at_start, build_parser
    ctx = Ctx(build_parser().parse_args(["--home", str(home), "serve"]))
    monkeypatch.setattr(updater, "auto_update", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run when off")))
    _maybe_update_at_start(ctx)                                                       # off: does nothing, contacts nobody
    updater.set_mode(ctx.conn, "auto")
    calls = []
    monkeypatch.setattr("os.execv", lambda exe, args: calls.append(args))
    monkeypatch.setattr(updater, "auto_update", lambda *a, **k: {"action": "applied", "message": "Updated to v99.0.0."})
    _maybe_update_at_start(ctx)
    assert calls and calls[0][1:3] == ["-m", "jobscout.cli"]                           # restarts into the new code
    monkeypatch.setattr(updater, "auto_update", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    _maybe_update_at_start(ctx)
    assert "update check skipped" in capsys.readouterr().err


def test_doctor_says_updates_are_off_and_lists_the_hosts(home, capsys):
    assert main(["--home", str(home), "--json", "doctor"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["updates"]["mode"] == "off" and "off" in rep["updates"]["default"]
    assert any("api.github.com" in h for h in rep["updates"]["hosts_if_you_turn_it_on"]) and rep["any_host_needs_credentials"] is False


def test_the_updater_is_covered_by_the_zero_credentials_audit():
    from jobscout import guards
    assert any(p.name == "updater.py" for p in guards.audited_files()) and guards.audit_sources() == []


# ---------------------------------------------------------------- the app
def app_for(home, fetcher=None):
    app = create_app(home, now_fn=lambda: T0, update_fetcher=fetcher)
    app.testing = True
    return app.test_client()


def token(c):
    return re.search(r'name="_token" value="([^"]+)"', c.get("/updates").get_data(as_text=True)).group(1)


@pytest.fixture
def ready(home, capsys):
    main(["--home", str(home), "demo"]); main(["--home", str(home), "scan", "--offline"]); capsys.readouterr()
    return home


def test_updates_page_and_banner_rules(ready):
    c = app_for(ready)
    page = c.get("/updates").get_data(as_text=True)
    assert "Updates" in page and "Off (default)" in page and 'value="off" checked' in page and "Check now" in page
    assert "is available" not in c.get("/").get_data(as_text=True)
    db = connect(ready / "jobscout.db")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0", "notes": "Big news", "url": "https://github.com/KishanVyas308/JobScout/releases/tag/v99.0.0"}))
    assert "is available" not in c.get("/").get_data(as_text=True)                    # mode is off: never nag, even if we know
    updater.set_mode(db, "notify")
    home_page = c.get("/").get_data(as_text=True)
    assert "v99.0.0 is available" in home_page and "(you have" in home_page and 'href="/updates"' in home_page
    assert "Update now" not in home_page and "Big news" in c.get("/updates").get_data(as_text=True)


def test_mode_form_needs_csrf_and_a_confirmation_for_auto(ready):
    c = app_for(ready)
    assert c.post("/updates/mode", data={"mode": "notify"}).status_code == 400
    t = token(c)
    c.post("/updates/mode", data={"_token": t, "mode": "notify"})
    assert updater.get_mode(connect(ready / "jobscout.db")) == "notify"
    r = c.post("/updates/mode", data={"_token": t, "mode": "auto"}, follow_redirects=True)
    assert "tick the box" in r.get_data(as_text=True) and updater.get_mode(connect(ready / "jobscout.db")) == "notify"
    c.post("/updates/mode", data={"_token": t, "mode": "auto", "confirm_auto": "on"})
    assert updater.get_mode(connect(ready / "jobscout.db")) == "auto"
    assert c.post("/updates/mode", data={"_token": t, "mode": "yolo"}).status_code == 400
    c.post("/updates/mode", data={"_token": t, "mode": "off"})
    assert updater.get_mode(connect(ready / "jobscout.db")) == "off"


def test_check_now_uses_the_network_only_when_pressed(ready, tmp_path):
    op = Opener(release_json())
    c = app_for(ready, fake_fetcher(tmp_path, op))
    t = token(c)
    c.get("/"); c.get("/updates"); c.get("/more")
    assert op.calls == []                                                             # browsing never contacts GitHub
    r = c.post("/updates/check", data={"_token": t}, follow_redirects=True)
    assert len(op.calls) == 1 and "v99.0.0 is available" in r.get_data(as_text=True)


def test_apply_and_rollback_buttons(ready, monkeypatch, tmp_path):
    c = app_for(ready)
    t = token(c)
    db = connect(ready / "jobscout.db")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    updater.set_meta(db, "update_previous", "abc123")
    monkeypatch.setattr(updater, "repo_root", lambda: tmp_path)                       # pretend this is a git install
    page = c.get("/updates").get_data(as_text=True)
    assert "Update now" in page and "Go back one version" in page
    monkeypatch.setattr(updater, "update_now", lambda conn, now, **k: {"ok": True, "message": "Updated to v99.0.0. Restart JobScout to use it.", "needs_pip": False})
    monkeypatch.setattr(updater, "rollback", lambda conn, **k: {"ok": True, "message": "Went back to the previous version."})
    assert "Restart JobScout" in c.post("/updates/apply", data={"_token": t}, follow_redirects=True).get_data(as_text=True)
    assert "Went back" in c.post("/updates/rollback", data={"_token": t}, follow_redirects=True).get_data(as_text=True)
    assert c.post("/updates/apply", data={"_token": t}, headers={"Host": "evil.example"}).status_code == 400


def test_non_git_installs_see_reinstall_instructions_instead_of_an_update_button(ready):
    c = app_for(ready)                                                                # repo_root() is None in tests
    db = connect(ready / "jobscout.db")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    page = c.get("/updates").get_data(as_text=True)
    assert "cannot update itself" in page and "pip install --upgrade git+https://github.com/KishanVyas308/JobScout" in page and ">Update now<" not in page


def test_banner_is_neutral_in_discreet_mode(tmp_path, capsys):
    sw = tmp_path / "s"
    from jobscout.config import data_dir
    main(["--home", str(sw), "init", "--from-json", str(data_dir() / "fixtures/demo/profile.example.switcher.json")]); capsys.readouterr()
    db = connect(sw / "jobscout.db")
    updater.set_meta(db, "update_latest", json.dumps({"tag": "v99.0.0"}))
    updater.set_mode(db, "notify")
    page = app_for(sw).get("/").get_data(as_text=True)
    assert "Notes v99.0.0 is available" in page and "JobScout" not in page


def test_more_page_links_to_updates(ready):
    assert 'href="/updates"' in app_for(ready).get("/more").get_data(as_text=True)


def test_tests_cannot_touch_the_real_checkout():
    assert updater.repo_root() is None and updater.install_kind() == "package"
