"""Phase 2: paste-to-lead, email import, answers bank, discovery, dashboard."""
from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from jobscout import discovery, emailimport, paste
from jobscout.cli import main
from jobscout.config import data_dir
from jobscout.dashboard.app import create_app
from jobscout.layers import l9_action
from jobscout.scheduler import runner

from conftest import T0

IN = data_dir() / "fixtures" / "inputs"


# ---------------------------------------------------------------- paste-to-lead
def test_parse_whatsapp_post():
    p = paste.parse_post((IN / "whatsapp_post.txt").read_text())
    assert p["company"] == "Zenith Demo Soft" and p["title"].startswith("Junior Python Developer")
    assert p["emails"] == ["hr@zenith-demo.example"] and p["phones"] == ["9876543210"]


def test_paste_creates_scored_lead_and_snowballs_company(conn, cfg, profile):
    r = paste.add_lead(conn, (IN / "whatsapp_post.txt").read_text(), T0, profile=profile, cfg=cfg)
    assert r["event"] == "new" and r["passed"] and r["score"] >= 60 and r["cities"] == ["Ahmedabad"]
    c = conn.execute("SELECT * FROM companies WHERE name='Zenith Demo Soft'").fetchone()
    assert c["added_via"] == "snowball" and c["ats"] == ""            # remembered, but never scanned without a source
    assert l9_action.today(conn, cfg, T0, mark=False)[0]["title"].startswith("Junior Python")


def test_paste_same_text_twice_is_one_lead(conn, cfg, profile):
    t = (IN / "whatsapp_post.txt").read_text()
    paste.add_lead(conn, t, T0)
    assert paste.add_lead(conn, t, T0)["event"] == "unchanged"
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1


def test_paste_flags_scam_signs_with_evidence_without_calling_it_a_scam(conn, cfg, profile):
    r = paste.add_lead(conn, (IN / "scam_post.txt").read_text(), T0, profile=profile, cfg=cfg)
    codes = {t["code"] for t in r["trust"]}
    assert {"fee", "unpaid", "free_email", "whatsapp_only"} <= codes
    assert all(t["evidence"] for t in r["trust"]) and "scam" not in json.dumps(r["trust"]).lower()
    assert r["passed"] is False and any("remote" in e for e in r["exclusions"])   # filtered, with a reason


def test_paste_never_touches_network(conn, monkeypatch):
    import socket
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    paste.add_lead(conn, "Hiring: QA Trainee at Foo Demo\nLocation: Surat\nSee https://foo-demo.example/job", T0)


# ---------------------------------------------------------------- email import
def test_eml_alert_is_split_into_one_lead_per_job():
    leads = emailimport.extract_leads(IN / "alert_sample.eml")
    assert len(leads) == 3
    assert "Orbit Demo Labs" in leads[0]["text"] and all(l["company_hint"] is None for l in leads)
    assert all("unsub" not in l["text"] for l in leads)


def test_mbox_and_board_sender_is_not_the_employer():
    leads = emailimport.extract_leads(IN / "alerts.mbox")
    assert len(leads) == 4                                          # 3 from the digest + 1 single employer mail
    assert leads[-1]["company_hint"] == "Lumen Demo Careers"


def test_import_email_cli_adds_leads_and_never_opens_links(tmp_path, capsys, monkeypatch):
    import socket
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); capsys.readouterr()
    assert main(["--home", h, "--json", "import-email", str(IN / "alert_sample.eml")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["new"] == 3
    main(["--home", h, "--json", "today", "--no-scan", "--peek", "--show-excluded"])
    t = json.loads(capsys.readouterr().out)
    titles = [l["title"] for l in t["leads"]] + [e["title"] for e in t["excluded"]]
    assert any("Junior Python Developer" in x for x in titles)
    assert any("Senior Java Architect" in e["title"] for e in t["excluded"])     # too senior: filtered, with reason


# ---------------------------------------------------------------- answers bank
def test_answers_bank_roundtrip_via_cli(tmp_path, capsys):
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); capsys.readouterr()
    main(["--home", h, "--json", "answers", "set", "notice period", "Immediate"])
    data = json.loads(capsys.readouterr().out)
    assert data["notice_period"] == "Immediate" and "expected_ctc" in data


# ---------------------------------------------------------------- discovery
def test_overpass_query_is_sanitised_and_parser_dedupes():
    assert "Ahmedabad" in discovery.overpass_query("Ahmedabad")
    q = discovery.overpass_query('Ahmedabad"];out;//')
    assert '"];out' not in q.split('"name"="')[1].split('"')[0]
    rows = discovery.parse_overpass((IN / "overpass_ahmedabad.json").read_text())
    assert [r["name"] for r in rows] == ["Orbit Demo Labs", "Pixel Demo Systems", "No Site Demo"]
    assert rows[2]["website"] == ""                                 # javascript: URL rejected
    with pytest.raises(ValueError):
        discovery.overpass_query("12345")


def test_overpass_host_is_the_only_host_and_offline_uses_cache(tmp_path, capsys):
    from jobscout.net import Fetcher
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    f = Fetcher(h / "cache", {discovery.OVERPASS_HOST}, offline=True)
    f.write_cache(discovery.overpass_url("Ahmedabad"), 200, (IN / "overpass_ahmedabad.json").read_text())
    assert main(["--home", str(h), "--json", "discover", "--offline", "overpass", "--city", "Ahmedabad"]) == 0
    assert json.loads(capsys.readouterr().out) == {"found": 3, "added": 3}
    main(["--home", str(h), "--json", "company", "list"])
    assert any(c["name"] == "Orbit Demo Labs" and c["added_via"] == "osm" for c in json.loads(capsys.readouterr().out))


def test_detect_ats_and_careers_link():
    d = discovery.detect_ats((IN / "company_homepage.html").read_text(), "https://orbit-demo.example/")
    assert d == {"ats": "lever", "ats_token": "orbit-demo", "careers_url": ""}
    d2 = discovery.detect_ats((IN / "homepage_careers_only.html").read_text(), "https://x.example/")
    assert d2["ats"] == "careers" and d2["careers_url"] == "https://x.example/join-us"
    assert discovery.detect_ats("<html>nothing</html>") == {}
    assert discovery.detect_ats('<a href="javascript:x()">careers</a>') == {}


def test_detect_cli_uses_cache_and_updates_company(tmp_path, capsys):
    from jobscout.net import Fetcher
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    main(["--home", str(h), "company", "add", "Orbit Demo Labs", "--website", "https://orbit-demo.example/"]); capsys.readouterr()
    Fetcher(h / "cache", {"orbit-demo.example"}, offline=True).write_cache("https://orbit-demo.example/", 200, (IN / "company_homepage.html").read_text())
    assert main(["--home", str(h), "--json", "discover", "--offline", "detect"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["found"][0]["ats"] == "lever"
    main(["--home", str(h), "--json", "company", "list"])
    assert [c for c in json.loads(capsys.readouterr().out) if c["name"] == "Orbit Demo Labs"][0]["ats"] == "lever"


# ---------------------------------------------------------------- sticky today
def test_sticky_today_survives_refresh_but_is_not_a_second_showing(conn, cfg, profile):
    paste.add_lead(conn, (IN / "whatsapp_post.txt").read_text(), T0, profile=profile, cfg=cfg)
    assert len(l9_action.today(conn, cfg, T0, sticky_hours=24)) == 1
    assert len(l9_action.today(conn, cfg, T0 + timedelta(hours=2), sticky_hours=24)) == 1     # refresh
    assert l9_action.today(conn, cfg, T0 + timedelta(hours=30), sticky_hours=24) == []
    assert len(l9_action.today(conn, cfg, T0 + timedelta(days=8), sticky_hours=24)) == 1      # the single reminder
    assert l9_action.today(conn, cfg, T0 + timedelta(days=40), sticky_hours=24) == []


# ---------------------------------------------------------------- dashboard
@pytest.fixture
def dash(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"])
    main(["--home", str(h), "--now", "2026-11-29T09:00:00+00:00", "scan", "--offline"])
    capsys.readouterr()
    app = create_app(h, now_fn=lambda: T0)
    app.testing = True
    return app.test_client(), h


def token(client):
    return re.search(r'name="_token" value="([^"]+)"', client.get("/").get_data(as_text=True)).group(1)


def test_dashboard_pages_render(dash):
    c, _ = dash
    for path in ("/", "/tracker", "/excluded", "/answers", "/paste", "/companies", "/attention"):
        r = c.get(path)
        assert r.status_code == 200, path
    body = c.get("/").get_data(as_text=True)
    assert "Associate Software Engineer (Python)" in body and "Why" not in "" and "match" in body
    assert "Sign to check" in body or "Walk-in" in body


def test_dashboard_has_no_external_assets_and_strict_csp(dash):
    c, _ = dash
    r = c.get("/")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    root = Path(__file__).resolve().parents[1] / "src/jobscout/dashboard"
    for f in list((root / "templates").glob("*.html")) + [root / "static/style.css"]:
        txt = f.read_text()
        assert not re.search(r'(src|href)=["\']https?://', txt), f.name
        assert "@import" not in txt and "<script" not in txt, f.name


def test_dashboard_rejects_foreign_host_and_missing_csrf(dash):
    c, _ = dash
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert c.post("/paste", data={"text": "hi"}).status_code == 400
    assert c.post("/act/abcdef", data={"action": "applied", "_token": "wrong"}).status_code == 400


def test_dashboard_apply_removes_lead_and_adds_tracker(dash):
    c, _ = dash
    html = c.get("/").get_data(as_text=True)
    lid = re.search(r"/lead/([0-9a-f]{10})", html).group(1)
    t = token(c)
    assert c.post(f"/act/{lid}", data={"_token": t, "action": "applied"}).status_code == 302
    assert lid not in c.get("/").get_data(as_text=True)
    assert "applied" in c.get("/tracker").get_data(as_text=True)


def test_dashboard_skip_requires_a_valid_reason(dash):
    c, h = dash
    lid = re.search(r"/lead/([0-9a-f]{10})", c.get("/").get_data(as_text=True)).group(1)
    t = token(c)
    c.post(f"/act/{lid}", data={"_token": t, "action": "skip", "reason": "nonsense"})
    c.post(f"/act/{lid}", data={"_token": t, "action": "skip", "reason": "low_pay"})
    from jobscout.db import connect
    reasons = [r[0] for r in connect(h / "jobscout.db").execute("SELECT reason FROM actions")]
    assert reasons == ["low_pay"]


def test_dashboard_paste_and_answers(dash):
    c, _ = dash
    t = token(c)
    r = c.post("/paste", data={"_token": t, "text": (IN / "whatsapp_post.txt").read_text()})
    body = r.get_data(as_text=True)
    assert "Zenith Demo Soft" in body and "Score" in body
    c.post("/answers", data={"_token": t, "notice_period": "Immediate", "_newkey": "pronouns", "_newval": "they/them"})
    page = c.get("/answers").get_data(as_text=True)
    assert 'value="Immediate"' in page and 'value="they/them"' in page


def test_dashboard_escapes_html_and_blocks_javascript_urls(dash):
    c, h = dash
    t = token(c)
    evil = "Role: <script>alert(1)</script> Developer\nCompany: <img src=x onerror=alert(1)>\nLocation: Ahmedabad\nLink javascript:alert(1)"
    c.post("/paste", data={"_token": t, "text": evil})
    for path in ("/", "/excluded", "/companies"):
        b = c.get(path).get_data(as_text=True)
        assert "<script>alert" not in b and "<img src=x" not in b
    from jobscout.db import connect
    conn = connect(h / "jobscout.db")
    conn.execute("UPDATE jobs SET url='javascript:alert(1)' WHERE source='paste'")
    conn.commit()
    assert 'href="javascript:' not in c.get("/").get_data(as_text=True)


def test_dashboard_without_profile_sends_you_to_setup(tmp_path):
    app = create_app(tmp_path / "empty")
    app.testing = False
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/setup")
    body = c.get("/setup").get_data(as_text=True)
    assert "set you up" in body and "Try with demo data" in body


def test_serve_refuses_non_local_host(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "serve", "--host", "0.0.0.0"]) == 2


def test_detect_runs_many_workers_without_touching_sqlite_off_thread(tmp_path, capsys):
    """Parallel homepage fetches: every company is reported (offline = cache miss), no thread/SQLite crash."""
    h = tmp_path / "home"
    main(["--home", str(h), "company", "add", "Alpha Soft", "--website", "https://alpha.example"])
    main(["--home", str(h), "company", "add", "Beta Soft", "--website", "https://beta.example"])
    capsys.readouterr()
    assert main(["--home", str(h), "--json", "discover", "--offline", "detect", "--workers", "8"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["checked"] == 2 and len(out["errors"]) == 2
    assert all("SQLite objects" not in e["error"] for e in out["errors"])
