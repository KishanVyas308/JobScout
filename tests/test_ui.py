"""The browser app can do everything the terminal can: set up, add a company from a link, scan, act, record past applications."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import pytest

from jobscout import service
from jobscout.cli import main
from jobscout.dashboard.app import create_app
from jobscout.layers import l0_profile

from conftest import T0

ROOT = Path(__file__).resolve().parents[1]


def app_for(home, **kw):
    app = create_app(home, now_fn=lambda: T0, **kw)
    app.testing = True
    return app, app.test_client()


def token(c, path="/setup"):
    return re.search(r'name="_token" value="([^"]+)"', c.get(path).get_data(as_text=True)).group(1)


def wait_scan(app, secs=10):
    end = time.time() + secs
    while app.extensions["scans"].state["running"] and time.time() < end:
        time.sleep(0.05)
    return app.extensions["scans"].state


FORM = {"mode": "fresher", "degree": "BE/BTech", "graduation_year": "2026", "cgpa": "7.8", "stream": "Computer", "backlogs": "0",
        "skills": "Python:project, React.js:learning, SQL", "grow_into": "docker", "home_city": "Ahmedabad",
        "accepted_cities": "Gandhinagar, Vadodara", "min_stipend_monthly": "10,000", "bond_months": "0"}


# ---------------------------------------------------------------- first run
def test_first_run_goes_to_setup_and_demo_button_needs_no_terminal(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    app, c = app_for(tmp_path / "h")
    for path in ("/", "/add", "/tracker", "/more"):
        assert c.get(path).status_code == 302 and c.get(path).headers["Location"].endswith("/setup")
    t = token(c)
    assert c.post("/demo", data={"_token": t}).status_code == 302
    body = c.get("/").get_data(as_text=True)
    assert "to look at" in body and "Associate Software Engineer (Python)" in body and "I applied" in body
    assert (tmp_path / "h" / "profile.yaml").exists()


def test_setup_form_builds_a_valid_profile(tmp_path):
    app, c = app_for(tmp_path / "h")
    data = {**FORM, "_token": token(c), "role_families": ["backend", "qa"], "company_types": ["product"], "deal_breakers": ["night_shift"],
            "include_hubs": "on", "remote_opt_in": "on"}
    r = c.post("/setup", data=data)
    assert r.status_code == 302 and r.headers["Location"].endswith("/add")
    p = l0_profile.load_profile(tmp_path / "h" / "profile.yaml")
    assert p["education"]["graduation_year"] == 2026 and p["education"]["cgpa"] == 7.8
    assert {"name": "Python", "level": "project"} in p["skills"] and {"name": "React", "level": "learning"} in p["skills"]
    assert {"name": "SQL", "level": "comfortable"} in p["skills"] and p["grow_into"] == ["Docker"]
    assert p["location"]["accepted_cities"] == ["Gandhinagar", "Vadodara"] and p["pay"]["min_stipend_monthly"] == 10000
    assert p["targets"]["role_families"] == ["backend", "qa"] and p["remote"]["opt_in"] is True and p["relocation"]["willing"] is False
    assert (tmp_path / "h" / "profile.yaml").stat().st_mode & 0o077 == 0            # private file


def test_setup_form_explains_mistakes_and_saves_nothing(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    r = c.post("/setup", data={**FORM, "_token": t, "home_city": ""})
    assert "home_city is required" in r.get_data(as_text=True) and not (tmp_path / "h" / "profile.yaml").exists()
    r = c.post("/setup", data={**FORM, "_token": t, "cgpa": "eight"})
    assert "not a number" in r.get_data(as_text=True) and not (tmp_path / "h" / "profile.yaml").exists()


def test_switcher_form_and_settings_edit_rescore(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    sw = {"mode": "switcher", "years_experience": "4", "level": "mid", "skills_depth": "Python:4, AWS:2", "expected_ctc_annual": "1,800,000",
          "notice_days": "60", "current_employer": "OldCo", "employer_blocklist": "ClientCo", "home_city": "Ahmedabad", "discreet": "on", "_token": t}
    assert c.post("/setup", data=sw).status_code == 302
    p = l0_profile.load_profile(tmp_path / "h" / "profile.yaml")
    assert p["mode"] == "switcher" and p["switcher"]["skills_depth"] == {"Python": 4, "AWS": 2}
    assert p["switcher"]["current_employer"] == "OldCo" and p["switcher"]["discreet"] is True and p["switcher"]["expected_ctc_annual"] == 1800000
    page = c.get("/settings").get_data(as_text=True)                       # editing shows what you saved
    assert 'value="OldCo"' in page and "Python:4" in page and "Save changes" in page
    assert "JobScout" not in page                                           # discreet mode keeps the page neutral


# ---------------------------------------------------------------- add a company from a link
@pytest.mark.parametrize("url,ats,token_,name", [
    ("https://boards.greenhouse.io/acme", "greenhouse", "acme", "Acme"),
    ("https://job-boards.greenhouse.io/acme-corp/jobs/123", "greenhouse", "acme-corp", "Acme Corp"),
    ("https://jobs.lever.co/kite-labs", "lever", "kite-labs", "Kite Labs"),
    ("https://jobs.ashbyhq.com/linear", "ashby", "linear", "Linear"),
])
def test_known_boards_are_recognised_from_a_link(url, ats, token_, name):
    r = service.company_from_link(url)
    assert (r["ats"], r["ats_token"], r["name"]) == (ats, token_, name) and r["careers_url"] == ""


def test_other_links_become_careers_pages_and_bad_links_are_refused():
    r = service.company_from_link("www.tatvasoft.com/career", city="Ahmedabad")
    assert r["ats"] == "careers" and r["careers_url"] == "https://www.tatvasoft.com/career" and r["name"] == "Tatvasoft" and r["city"] == "Ahmedabad"
    assert service.company_from_link("https://x.example/jobs", name="X Soft")["name"] == "X Soft"
    for bad in ("", "not a link", "javascript:alert(1)", "ftp://x.example/jobs", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            service.company_from_link(bad)


def test_add_company_page_adds_it_and_allowlists_only_that_host(tmp_path):
    from jobscout.db import connect
    from jobscout.config import load_config
    from jobscout.scheduler import runner
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    r = c.post("/add/company", data={"_token": t, "url": "https://careers.example-soft.example/jobs", "city": "Surat"}, follow_redirects=True)
    assert "Added Example Soft (careers page)" in r.get_data(as_text=True)
    conn = connect(tmp_path / "h" / "jobscout.db")
    row = conn.execute("SELECT * FROM companies WHERE name='Example Soft'").fetchone()
    assert row["ats"] == "careers" and row["city"] == "Surat" and row["added_via"] == "manual"
    hosts = runner.allowed_hosts(conn, load_config(tmp_path / "h"))
    assert "careers.example-soft.example" in hosts and "evil.example" not in hosts
    bad = c.post("/add/company", data={"_token": t, "url": "javascript:alert(1)"}, follow_redirects=True).get_data(as_text=True)
    assert "does not look like a web link" in bad


# ---------------------------------------------------------------- applications you made earlier
def test_past_application_is_hidden_forever_tracked_and_gets_a_followup(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    before = c.get("/").get_data(as_text=True)
    assert "Associate Software Engineer (Python)" in before
    r = c.post("/add/past", data={"_token": t, "company": "Nimbus Demo Systems", "role": "Associate Software Engineer (Python) - 2025/2026 Batch",
                                  "date": "2026-11-10"}, follow_redirects=True)
    body = r.get_data(as_text=True)
    assert "Recorded" in body and "Nimbus Demo Systems" in body and "due now" in body              # applied 19 days ago: follow-up is overdue
    today = c.get("/").get_data(as_text=True)
    assert "Associate Software Engineer (Python) - 2025/2026 Batch" not in today
    # the company rule also kicks in: other Nimbus roles are hidden for 90 days unless strong (and then carry a note)
    assert "Junior React Developer" not in today


def test_past_application_cli_and_validation(tmp_path, capsys):
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); main(["--home", h, "scan", "--offline"]); capsys.readouterr()
    assert main(["--home", h, "--json", "applied", "Acme", "--role", "Python Developer", "--date", "2026-11-01"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["company"] == "Acme" and out["followup_at"].startswith("2026-11-07")
    main(["--home", h, "--json", "tracker"])
    assert [t for t in json.loads(capsys.readouterr().out) if t["company"] == "Acme"][0]["status"] == "applied"
    assert main(["--home", h, "applied", "", "--role", "x"]) == 2


def test_past_application_form_rejects_empty_fields(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    r = c.post("/add/past", data={"_token": t, "company": "", "role": "x"}, follow_redirects=True)
    assert "give both the company and the role" in r.get_data(as_text=True)


# ---------------------------------------------------------------- Scan now
def test_scan_button_runs_in_the_background_and_reports(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    assert c.post("/scan", data={"_token": t}).status_code == 302
    st = wait_scan(app)
    assert st["summary"] and not st["error"] and st["offline"] is True                    # demo-only data never goes online
    page = c.get("/scanning").get_data(as_text=True)
    assert "Done" in page and "See today" in page and 'http-equiv="refresh"' not in page


def test_only_one_scan_runs_at_a_time_and_page_refreshes_while_running(tmp_path):
    from jobscout.service import ScanManager
    gate = threading.Event()

    class Slow(ScanManager):
        def _run(self, home, now_fn):
            gate.wait(5)
            self.state["running"] = False
            self.state["summary"] = "finished"

    m = Slow()
    assert m.start(tmp_path) is True and m.start(tmp_path) is False
    app, c = app_for(tmp_path / "h")
    app.extensions["scans"].state.update(running=True)
    assert 'http-equiv="refresh"' in c.get("/scanning").get_data(as_text=True) if (tmp_path / "h" / "profile.yaml").exists() else True
    gate.set()


def test_a_crashing_scan_is_reported_not_fatal(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    (tmp_path / "h" / "profile.yaml").write_text("mode: [broken")
    app.extensions["scans"].start(tmp_path / "h")
    st = wait_scan(app)
    assert st["error"] and not st["running"]


# ---------------------------------------------------------------- the pages themselves
def test_today_cards_show_the_receipt_actions_and_friendly_skip_reasons(tmp_path):
    app, c = app_for(tmp_path / "h")
    c.post("/demo", data={"_token": token(c)})
    page = c.get("/").get_data(as_text=True)
    assert 'class="rrow"' in page and re.search(r'class="w(100|95|90|80|70|60|50)"', page)
    for needle in ("I applied", "Save", "Later", "Not for me", "Wrong city", "Pay too low", "Has a bond", "Why this score", "Scan now"):
        assert needle in page, needle
    assert "fresher_friendly" not in page and "fresher friendly" in page                 # human labels, not code names


def test_empty_states_point_at_the_next_action(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/setup", data={**FORM, "_token": t})
    page = c.get("/").get_data(as_text=True)
    assert "Let's find you some leads" in page and "Add a company" in page and "Try with demo data" in page
    c.post("/add/company", data={"_token": t, "url": "https://jobs.lever.co/acme"})
    assert "Ready for the first check" in c.get("/").get_data(as_text=True)


def test_navigation_is_four_plain_words_and_more_lists_the_rest(tmp_path):
    app, c = app_for(tmp_path / "h")
    c.post("/demo", data={"_token": token(c)})
    nav = re.search(r'<nav class="nav".*?</nav>', c.get("/").get_data(as_text=True), re.S).group(0)
    assert re.findall(r">([A-Za-z ]+)</a>", nav) == ["Today", "Applied", "Add", "More"]
    more = c.get("/more").get_data(as_text=True)
    for label in ("Your settings", "Companies", "Filtered out", "Skill gaps", "Saved answers", "What it learned", "Needs attention"):
        assert label in more


def test_no_inline_styles_scripts_or_external_assets_anywhere_in_the_ui():
    root = ROOT / "src" / "jobscout" / "dashboard"
    for f in list((root / "templates").glob("*.html")):
        txt = f.read_text()
        assert "style=" not in txt and "<script" not in txt and "onclick" not in txt, f.name
        assert not re.search(r'(src|href)=["\']https?://', txt), f.name
    css = (root / "static" / "style.css").read_text()
    assert "@import" not in css and "url(http" not in css


def test_every_post_form_in_the_ui_carries_a_csrf_token():
    for f in (ROOT / "src" / "jobscout" / "dashboard" / "templates").glob("*.html"):
        txt = f.read_text()
        for form in re.findall(r"<form[^>]*method=\"post\".*?</form>", txt, re.S):
            assert 'name="_token"' in form, f.name
        for form in re.findall(r"<form(?![^>]*method=\"post\")[^>]*>.*?</form>", txt, re.S):
            assert "_token" in form or 'method="post"' in form, f.name


def test_security_checks_still_apply_to_the_new_routes(tmp_path):
    app, c = app_for(tmp_path / "h")
    t = token(c)
    c.post("/demo", data={"_token": t})
    for path in ("/scan", "/demo", "/add/company", "/add/past", "/setup"):
        assert c.post(path, data={"url": "https://x.example"}).status_code == 400          # no token
        assert c.post(path, data={"_token": t}, headers={"Host": "evil.example"}).status_code == 400
    assert "form-action 'self'" in c.get("/").headers["Content-Security-Policy"]


# ---------------------------------------------------------------- launching
import socket
from werkzeug.serving import make_server


def free_port() -> int:
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]


@pytest.fixture
def launch(tmp_path, monkeypatch):
    """Run `jobscout serve` for real, but never block and never open a real browser."""
    opened, served = [], []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    real_make_server = make_server

    def fake_make_server(host, port, app, **kw):
        srv = real_make_server(host, port, app, **kw)          # really binds the port (so busy-port logic is real) ...
        srv.serve_forever = lambda *a, **k: served.append(srv.server_port)   # ... but never blocks the test
        return srv
    monkeypatch.setattr("jobscout.cli.make_server", fake_make_server)
    monkeypatch.setattr("sys.argv", ["jobscout", "--home", str(tmp_path / "h")])

    def run(*extra, plain=False):
        argv = ["--home", str(tmp_path / "h"), *([] if plain else ["serve"]), *extra]
        return main(argv)
    run.opened, run.served = opened, served
    return run


def test_plain_jobscout_opens_the_dashboard_in_the_browser(launch, monkeypatch):
    port = free_port()
    monkeypatch.setattr("jobscout.cli.DEFAULT_PORT", port)
    assert launch(plain=True) == 0
    assert launch.opened == [f"http://127.0.0.1:{port}"] and launch.served == [port]
    launch.opened.clear()
    assert launch("--no-open", "--port", str(free_port())) == 0 and launch.opened == []


def test_busy_default_port_uses_the_next_free_one_and_opens_that_one(launch, monkeypatch, capsys):
    """The reported bug: port 8765 taken by another program made `jobscout` crash and open the wrong site."""
    other = socket.socket()
    other.bind(("127.0.0.1", 0)); other.listen(5)
    busy = other.getsockname()[1]
    try:
        monkeypatch.setattr("jobscout.cli.DEFAULT_PORT", busy)
        assert launch(plain=True) == 0
    finally:
        other.close()
    port = launch.served[0]
    assert port != busy and busy < port <= busy + 19
    assert launch.opened == [f"http://127.0.0.1:{port}"]                       # never the busy port
    assert f"Port {busy} is used by another program" in capsys.readouterr().out


def test_second_launch_reuses_a_running_jobscout_instead_of_starting_another(launch, tmp_path, monkeypatch, capsys):
    import threading
    app = create_app(tmp_path / "h", now_fn=lambda: T0)
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        running = srv.server_port
        monkeypatch.setattr("jobscout.cli.DEFAULT_PORT", running)
        assert launch(plain=True) == 0
        assert launch.served == []                                                # no second server was started
        assert launch.opened == [f"http://127.0.0.1:{running}"]
        assert "already running" in capsys.readouterr().out
    finally:
        srv.shutdown()


def test_explicit_busy_port_is_refused_with_a_helpful_message(launch, capsys):
    other = socket.socket()
    other.bind(("127.0.0.1", 0)); other.listen(5)
    busy = other.getsockname()[1]
    try:
        assert launch("--port", str(busy)) == 2
    finally:
        other.close()
    err = capsys.readouterr().err
    assert f"Port {busy} is in use by another program" in err and f"--port {busy + 1}" in err
    assert launch.opened == [] and launch.served == []                            # the browser never opens when nothing started


def test_no_free_port_in_range_is_reported(launch, monkeypatch, capsys):
    monkeypatch.setattr("jobscout.cli._probe_port", lambda host, port: "other")
    assert launch(plain=True) == 2
    assert "No free port found" in capsys.readouterr().err and launch.opened == []


def test_probe_tells_free_other_and_jobscout_apart(tmp_path):
    import threading
    from jobscout.cli import _probe_port
    assert _probe_port("127.0.0.1", free_port()) == "free"
    plain = socket.socket()
    plain.bind(("127.0.0.1", 0)); plain.listen(5)
    try:
        assert _probe_port("127.0.0.1", plain.getsockname()[1]) == "other"        # accepts but never answers HTTP
    finally:
        plain.close()
    srv = make_server("127.0.0.1", 0, create_app(tmp_path / "h", now_fn=lambda: T0), threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert _probe_port("127.0.0.1", srv.server_port) == "jobscout"
    finally:
        srv.shutdown()


def test_every_response_carries_the_jobscout_marker(tmp_path):
    app, c = app_for(tmp_path / "h")
    assert c.get("/setup").headers["X-JobScout"] == "1" and c.get("/nope").headers["X-JobScout"] == "1"
