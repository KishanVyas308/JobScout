"""Phase 3: switcher mode, referrals, discreet mode, feeds, city packs, private-network dashboard."""
from __future__ import annotations

import base64
import json
from datetime import timedelta

import pytest

from jobscout import auth, referrals
from jobscout.cli import main
from jobscout.config import data_dir
from jobscout.dashboard.app import create_app
from jobscout.layers import l0_profile, l3_normalise, l5_filters, l6_scoring, l9_action
from jobscout.scheduler import runner
from jobscout.sources import ADAPTERS

from conftest import T0, offline_fetcher

FX = data_dir() / "fixtures"


@pytest.fixture
def sw(tmp_path):
    return l0_profile.load_profile(FX / "demo" / "profile.switcher.yaml")


def norm(cities, tax, title="Backend Engineer", loc="Ahmedabad", desc="3-5 years. Python, Django. 20-26 LPA.", company="Acme"):
    return l3_normalise.normalise_job({"title": title, "location": loc, "description": desc},
                                      {"name": company, "type": "product"}, cities, tax)


# ---------------------------------------------------------------- switcher filters
def test_switcher_profile_validates_and_wizard_asks_switcher_questions():
    p = l0_profile.normalise_profile({"mode": "switcher", "location": {"home_city": "Pune"},
                                      "switcher": {"years_experience": 5, "level": "senior"}})
    assert l0_profile.validate(p) == []
    assert l0_profile.validate({**p, "switcher": {**p["switcher"], "level": "ceo"}})
    answers = iter(["switcher", "6", "senior", "Python:5, AWS:3", "backend", "1500000", "", "", "2400000", "30", "y", "Acme", "BigClient",
                    "y", "Pune", "", "y", "y", "0", "", "n"])
    out = l0_profile.run_wizard(lambda _: next(answers), lambda *_: None)
    assert out["mode"] == "switcher" and out["switcher"]["skills_depth"] == {"Python": 5, "AWS": 3}
    assert out["switcher"]["expected_ctc_annual"] == 2400000 and out["switcher"]["notice_days"] == 30
    assert out["switcher"]["buyout_possible"] is True and out["switcher"]["discreet"] is True
    assert out["switcher"]["employer_blocklist"] == ["BigClient"]


def codes(n, p, cities, cfg):
    return {e["code"] for e in l5_filters.apply_filters(n, p, cities, cfg)[0]}


def test_no_step_down_and_stretch(cities, tax, sw, cfg):
    assert codes(norm(cities, tax), sw, cities, cfg) == set()
    assert "level" in codes(norm(cities, tax, "Junior Developer", desc="0-2 years. Python. 20-26 LPA"), sw, cities, cfg)
    assert "experience" in codes(norm(cities, tax, "Staff Engineer", desc="9+ years. Python"), sw, cities, cfg)
    n = norm(cities, tax, "Senior Engineer", desc="6+ years. Python. 25-30 LPA")
    ex, warn = l5_filters.apply_filters(n, sw, cities, cfg)
    assert ex == [] and any("stretch" in w for w in warn)


def test_notice_period_fit_and_buyout(cities, tax, sw, cfg):
    n = norm(cities, tax, desc="3-5 years. Python. 20-26 LPA. 30 days notice max.")
    assert "notice" in codes(n, sw, cities, cfg)
    sw2 = {**sw, "switcher": {**sw["switcher"], "buyout_possible": True}}
    ex, warn = l5_filters.apply_filters(n, sw2, cities, cfg)
    assert ex == [] and any("buyout" in w for w in warn)
    ok = norm(cities, tax, desc="3-5 years. Python. 20-26 LPA. Notice period up to 90 days.")
    assert "notice" not in codes(ok, sw, cities, cfg)
    soft = norm(cities, tax, desc="3-5 years. Python. 20-26 LPA. Immediate joiners preferred.")
    assert "notice" not in codes(soft, sw, cities, cfg)          # a preference, not a rule


def test_pay_floor_uses_expected_ctc_with_tolerance(cities, tax, sw, cfg):
    assert "ctc" in codes(norm(cities, tax, desc="3-5 years. Python. 10-12 LPA"), sw, cities, cfg)
    assert "ctc" not in codes(norm(cities, tax, desc="3-5 years. Python. 16-17.5 LPA"), sw, cities, cfg)   # within 90% of 18 LPA
    assert "ctc" not in codes(norm(cities, tax, desc="3-5 years. Python."), sw, cities, cfg)               # unstated is not a failure


def test_employer_block_covers_current_employer_clients_and_mentions(cities, tax, sw, cfg):
    assert "blocklist" in codes(norm(cities, tax, company="Banyan Demo Tech"), sw, cities, cfg)
    assert "blocklist" in codes(norm(cities, tax, company="kite demo labs"), sw, cities, cfg)
    n = norm(cities, tax, desc="3-5 years. Python. 20-26 LPA. Client: Banyan Demo Tech.")
    assert "blocklist" in codes(n, sw, cities, cfg)
    assert "blocklist" not in codes(norm(cities, tax), sw, cities, cfg)


def test_fresher_only_rules_do_not_apply_to_switchers(cities, tax, sw, cfg):
    n = norm(cities, tax, desc="3-5 years. Python. 20-26 LPA. 2025 batch only. 60% throughout. BCA only.")
    assert not codes(n, sw, cities, cfg) & {"batch", "degree", "percent"}


# ---------------------------------------------------------------- switcher scoring
def test_switcher_score_weights_and_reasons(cities, tax, sw, cfg):
    b = l6_scoring.score_job(norm(cities, tax), sw, cities, cfg, T0)
    assert set(b["components"]) == {"skills", "level", "pay", "notice", "city", "terms", "freshness"}
    assert sum(c["weight"] for c in b["components"].values()) == 100 and all(c["reason"] for c in b["components"].values())
    assert b["score"] == round(sum(c["points"] for c in b["components"].values()))


def test_switcher_score_prefers_depth_pay_and_notice(cities, tax, sw, cfg):
    s = lambda **k: l6_scoring.score_job(norm(cities, tax, **k), sw, cities, cfg, T0)["score"]
    base = s(desc="3-5 years. Python, Django. 20-26 LPA. Notice up to 90 days.")
    assert base > s(desc="3-5 years. Python, Django. 14-17 LPA. Notice up to 90 days.")           # pay
    assert base > s(desc="3-5 years. Java, Spring Boot, Kafka. 20-26 LPA. Notice up to 90 days.")  # depth
    assert base > s(desc="3-5 years. Python, Django. 20-26 LPA. 30 days notice max.")               # notice


# ---------------------------------------------------------------- end to end switcher demo
def run_cli(h, *argv, capsys):
    code = main(["--home", str(h), "--json", *argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip()[:1] in "{[" else out)


def test_switcher_demo_end_to_end_with_referrals(tmp_path, capsys):
    h = tmp_path / "h"
    run_cli(h, "demo", "--mode", "switcher", capsys=capsys)
    run_cli(h, "scan", "--offline", capsys=capsys)
    _, imp = run_cli(h, "connections", str(FX / "inputs" / "linkedin_connections.csv"), capsys=capsys)
    assert imp["imported"] == 4 and imp["companies"] == 3
    _, t = run_cli(h, "today", "--no-scan", "--peek", "--show-excluded", capsys=capsys)
    titles = {l["title"] for l in t["leads"]}
    assert {"Senior Python Engineer", "DevOps Engineer"} <= titles
    assert not any(l["company"] in ("Kite Demo Labs", "Banyan Demo Tech") for l in t["leads"])    # blocked employers
    top = next(l for l in t["leads"] if l["title"] == "Senior Python Engineer")
    assert {r["name"] for r in top["referrals"]} == {"Asha Demo", "Ravi Sample"}
    why = " ".join(e["reasons"][0] for e in t["excluded"] if e["title"] == "Backend Engineer (SDE-2)")
    assert "30 days" in why and "60" in why
    _, ref = run_cli(h, "referral", top["id"], capsys=capsys)
    assert len(ref["contacts"]) == 2 and "refer" in ref["drafts"][0].lower() and "Asha" in ref["drafts"][0]


def test_linkedin_csv_parsing_and_company_matching(conn, tmp_path):
    r = referrals.import_linkedin_csv(conn, FX / "inputs" / "linkedin_connections.csv")
    assert r["imported"] == 4
    assert [p["name"] for p in referrals.match(conn, "Orbit Demo Works")] == ["Ravi Sample", "Asha Demo"] or \
        {p["name"] for p in referrals.match(conn, "Orbit Demo Works")} == {"Asha Demo", "Ravi Sample"}
    assert referrals.match(conn, "Nimbus Demo Systems")[0]["name"] == "Neha Placeholder"      # "Private Limited" suffix ignored
    assert referrals.match(conn, "Nobody Corp") == [] and referrals.match(conn, "Unknown (pasted)") == []
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        referrals.import_linkedin_csv(conn, bad)


# ---------------------------------------------------------------- discreet mode
def test_discreet_mode_writes_no_digest_and_neutral_dashboard(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo", "--mode", "switcher"]); main(["--home", str(h), "scan", "--offline"]); capsys.readouterr()
    prof = h / "profile.yaml"
    prof.write_text(prof.read_text().replace("discreet: false", "discreet: true"))
    assert main(["--home", str(h), "digest"]) == 2 and not (h / "digests").exists()
    assert main(["--home", str(h), "digest", "--force"]) == 0
    app = create_app(h, now_fn=lambda: T0)
    body = app.test_client().get("/").get_data(as_text=True)
    assert "<title>Notes</title>" in body and "JobScout" not in body


# ---------------------------------------------------------------- feeds
def test_feed_adapters_parse_fixtures_and_filter_by_location():
    rem = ADAPTERS["remotive"].parse((FX / "feeds" / "remotive.json").read_text(), {})
    assert [j.ext_id for j in rem] == ["9001", "9003"]                        # "Germany only" dropped
    assert rem[0].company_name == "Feedco Demo" and rem[0].location == "Remote (Worldwide)"
    ok = ADAPTERS["remoteok"].parse((FX / "feeds" / "remoteok.json").read_text(), {})
    assert [j.ext_id for j in ok] == ["7001"] and ok[0].company_name == "Okco Demo"      # legal notice + US-only dropped


def test_feed_declares_hosts_and_two_employers_are_not_merged(tmp_path, conn, cfg, sw, capsys):
    from jobscout.net import Fetcher
    from jobscout.cli import upsert_company
    assert ADAPTERS["remotive"].hosts == ("remotive.com",) and ADAPTERS["remoteok"].hosts == ("remoteok.com",)
    upsert_company(conn, {"name": "Remotive (feed)", "ats": "remotive"}, "feed")
    f = Fetcher(tmp_path / "c", {"remotive.com"}, offline=True)
    body = json.loads((FX / "feeds" / "remotive.json").read_text())
    body["jobs"][1]["candidate_required_location"] = "Worldwide"
    body["jobs"][1]["title"] = "Backend Engineer (Python)"            # same title, different employer
    f.write_cache(ADAPTERS["remotive"].url({}), 200, json.dumps(body))
    sw["remote"]["opt_in"] = True
    s = runner.run_scan(conn, cfg, sw, f, T0, offline=True)
    assert s.new == 3
    rows = conn.execute("SELECT data FROM jobs").fetchall()
    assert {json.loads(r["data"])["company"] for r in rows} == {"Feedco Demo", "Eurocorp Demo"}


def test_feed_enable_disable_cli_and_remote_stays_hidden_without_opt_in(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    assert main(["--home", str(h), "feed", "enable", "remotive"]) == 0
    assert "opt in" in capsys.readouterr().out
    main(["--home", str(h), "--json", "feed", "list"])
    assert json.loads(capsys.readouterr().out)["remotive"] is True
    main(["--home", str(h), "feed", "disable", "remotive"]); capsys.readouterr()
    main(["--home", str(h), "--json", "feed", "list"])
    assert json.loads(capsys.readouterr().out)["remotive"] is False


# ---------------------------------------------------------------- city packs
@pytest.mark.parametrize("raw,city", [
    ("Indore, Madhya Pradesh", "Indore"), ("Vijay Nagar, Indore", "Indore"), ("Jaipur", "Jaipur"), ("Sitapura, Jaipur", "Jaipur"),
    ("Aurangabad", "Chhatrapati Sambhajinagar"), ("Nagpur (MIHAN)", "Nagpur"), ("Trichy", "Tiruchirappalli"),
    ("Mangalore", "Mangaluru"), ("Vizag", "Visakhapatnam"), ("Trivandrum", "Thiruvananthapuram"), ("Bhopal", "Bhopal"),
])
def test_new_city_packs(cities, raw, city):
    assert cities.resolve(raw)["cities"] == [city]


def test_no_duplicate_city_names_across_packs():
    import yaml
    names = [c["name"] for f in (data_dir() / "packs" / "cities").glob("*.yaml") for c in yaml.safe_load(f.read_text())["cities"]]
    assert len(names) == len(set(names))


def test_tier_two_city_as_home_makes_neighbours_tier_b(cities):
    p = {"location": {"home_city": "Indore", "accepted_cities": ["Bhopal"], "include_hubs": True}}
    assert cities.tier("Indore", p) == "A" and cities.tier("Bhopal", p) == "B" and cities.tier("Pune", p) == "C"


# ---------------------------------------------------------------- private-network dashboard
def test_password_hash_is_salted_and_verified(tmp_path):
    auth.set_password(tmp_path, "correct horse")
    assert auth.enabled(tmp_path) and auth.verify(tmp_path, "correct horse") and not auth.verify(tmp_path, "wrong")
    d = json.loads((tmp_path / auth.FILE).read_text())
    assert "correct horse" not in json.dumps(d) and len(d["salt"]) == 32
    with pytest.raises(ValueError):
        auth.set_password(tmp_path, "short")


def basic(pw, user="me"):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def test_dashboard_requires_password_once_set_and_allows_private_ip_host(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    app = create_app(h, now_fn=lambda: T0)
    assert app.test_client().get("/", headers={"Host": "192.168.1.20:8765"}).status_code == 400    # no password: loopback only
    auth.set_password(h, "correct horse")
    c = app.test_client()
    assert c.get("/").status_code == 401
    assert c.get("/", headers=basic("wrong")).status_code == 401
    assert c.get("/", headers=basic("correct horse")).status_code == 200
    assert c.get("/", headers={**basic("correct horse"), "Host": "192.168.1.20:8765"}).status_code == 200
    assert c.get("/", headers={**basic("correct horse"), "Host": "8.8.8.8"}).status_code == 400    # public IP never accepted
    assert c.get("/", headers={**basic("correct horse"), "Host": "evil.example"}).status_code == 400


def test_dashboard_locks_out_after_repeated_bad_passwords(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    auth.set_password(h, "correct horse")
    c = create_app(h, now_fn=lambda: T0).test_client()
    for _ in range(5):
        assert c.get("/", headers=basic("nope")).status_code == 401
    assert c.get("/", headers=basic("correct horse")).status_code == 429


@pytest.mark.parametrize("host", ["0.0.0.0", "8.8.8.8", "example.com", "::"])
def test_serve_refuses_wildcard_public_and_named_hosts(tmp_path, host):
    assert main(["--home", str(tmp_path), "serve", "--host", host]) == 2


def test_serve_private_ip_needs_password_first(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "serve", "--host", "192.168.1.20"]) == 2
    assert "set-password" in capsys.readouterr().err


def test_zero_account_audit_still_clean_with_feeds():
    from jobscout import guards
    assert guards.audit_sources() == []
