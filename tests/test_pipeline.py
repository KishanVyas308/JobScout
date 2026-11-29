"""Adapters on fixtures, baseline+diff, suppression rules, scheduler (timeout, breaker, resume), filters, scoring."""
from __future__ import annotations

import json
import time
from datetime import timedelta

import pytest

from jobscout import demo as demo_mod
from jobscout.config import data_dir
from jobscout.layers import l3_normalise, l5_filters, l6_scoring, l7_trust, l9_action
from jobscout.scheduler import runner
from jobscout.sources import ADAPTERS
from jobscout.sources.base import Adapter, Collected, RawJob

from conftest import T0, offline_fetcher

FX = data_dir() / "fixtures" / "demo"


def scan(conn, cfg, profile, cache, now, **kw):
    return runner.run_scan(conn, cfg, profile, offline_fetcher(cache, conn, cfg), now, offline=True, **kw)


# ---------------------------------------------------------------- adapters on fixtures
def test_greenhouse_adapter_parses_fixture():
    jobs = ADAPTERS["greenhouse"].parse((FX / "day1/greenhouse_demo-nimbus.json").read_text(), {})
    assert len(jobs) == 4 and jobs[0].ext_id == "101" and "Ahmedabad" in jobs[0].location
    assert "<" not in jobs[0].description or "&lt;" in jobs[0].description   # Greenhouse sends escaped HTML


def test_lever_adapter_parses_fixture():
    jobs = ADAPTERS["lever"].parse((FX / "day1/lever_demo-kite.json").read_text(), {})
    assert len(jobs) == 5 and jobs[0].location == "Gandhinagar" and jobs[0].posted_at == "2026-11-25"


def test_ashby_adapter_parses_fixture():
    jobs = ADAPTERS["ashby"].parse((FX / "day1/ashby_demo-banyan.json").read_text(), {})
    assert [j.ext_id for j in jobs] == ["b-1", "b-2", "b-3"]


def test_careers_adapter_jsonld_leads_and_change_detector():
    ad = ADAPTERS["careers"]
    co = {"careers_url": "https://careers.sutra-demo.example/jobs", "city": "Surat", "name": "S"}
    d1 = (FX / "day1/careers_sutra-demo.html").read_text()
    jobs = ad.parse(d1, co)
    assert {j.ext_id for j in jobs if j.kind == "job"} == {"S-11", "S-12"}
    leads = [j for j in jobs if j.kind == "lead"]
    assert len(leads) == 2 and any("careers@sutra-demo.example" in j.description for j in leads)

    class F:                                    # tiny fetcher stand-in
        def __init__(self, t): self.t = t
        def get(self, url, documented_api=False):
            from jobscout.net import Response
            return Response(url, 200, self.t)
    first = ad.collect(F(d1), co, None)
    second = ad.collect(F((FX / "day2/careers_sutra-demo.html").read_text()), co, first.snapshot)
    assert first.page_changes == []
    assert any("Campus hiring" in c for c in second.page_changes)
    assert {j.ext_id for j in second.jobs if j.kind == "job"} == {"S-11", "S-12", "S-13"}


# ---------------------------------------------------------------- baseline + diff
def test_first_scan_is_baseline_second_scan_reports_only_changes(demo_env, cfg, profile):
    tmp, conn = demo_env
    s1 = scan(conn, cfg, profile, tmp / "cache", T0)
    assert s1.baseline and s1.new == 21 and s1.checked == 5 and s1.skipped == 1 and s1.failed == 0

    # identical data later: nothing changed
    s_same = scan(conn, cfg, profile, tmp / "cache", T0 + timedelta(days=8))
    assert (s_same.new, s_same.edited, s_same.closed, s_same.reopened) == (0, 0, 0, 0) and not s_same.baseline

    # next day's snapshot: 2 new, 1 pay edit, 1 closed
    demo_mod.prime_cache(tmp / "cache", day=2)
    s2 = scan(conn, cfg, profile, tmp / "cache", T0 + timedelta(days=16))
    assert s2.new == 3 and s2.edited == 1 and s2.closed == 1       # Nimbus react + Kite intern + Sutra .NET


def test_edit_closed_and_reopened_states(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    demo_mod.prime_cache(tmp / "cache", day=2)
    scan(conn, cfg, profile, tmp / "cache", T0 + timedelta(days=8))
    row = conn.execute("SELECT * FROM jobs WHERE ext_id='103'").fetchone()
    assert row["status"] == "closed" and row["first_seen"]
    ev = [e["event"] for e in conn.execute("SELECT event FROM job_events WHERE fingerprint=?", (row["fingerprint"],))]
    assert ev == ["new", "closed"]
    edited = conn.execute("SELECT detail FROM job_events WHERE event='edited'").fetchall()
    assert any("pay" in e["detail"] for e in edited)
    # it comes back
    demo_mod.prime_cache(tmp / "cache", day=1)
    scan(conn, cfg, profile, tmp / "cache", T0 + timedelta(days=16))
    row = conn.execute("SELECT * FROM jobs WHERE ext_id='103'").fetchone()
    assert row["status"] == "open" and row["reopened_at"]
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE ext_id='103'").fetchone()[0] == 1   # same identity, first_seen kept


def test_repost_with_new_id_keeps_identity_and_cross_source_duplicate(conn, cities, tax):
    from jobscout.layers import l4_identity
    co = {"name": "X", "type": "product"}
    n = lambda title: l3_normalise.normalise_job({"title": title, "location": "Ahmedabad", "description": "0-1 yrs Python"}, co, cities, tax)
    cid = conn.execute("INSERT INTO companies(name) VALUES('X')").lastrowid
    fp, ev = l4_identity.upsert_job(conn, cid, "greenhouse", "1", n("Python Developer"), 1, "2026-01-01T00:00:00+00:00")
    assert ev == "new"
    fp2, ev2 = l4_identity.upsert_job(conn, cid, "careers", "abc", n("Python  Developer"), 1, "2026-01-02T00:00:00+00:00")
    assert fp2 == fp and ev2 == "duplicate"                      # same JD via another source
    l4_identity.close_unseen(conn, cid, "greenhouse", set(), 2, "2026-02-01T00:00:00+00:00")
    fp3, ev3 = l4_identity.upsert_job(conn, cid, "greenhouse", "999", n("Python Developer"), 3, "2026-03-01T00:00:00+00:00")
    assert fp3 == fp and ev3 == "reposted"
    assert conn.execute("SELECT first_seen FROM jobs WHERE fingerprint=?", (fp,)).fetchone()[0].startswith("2026-01-01")


# ---------------------------------------------------------------- filters / scoring / trust
def _norm(cities, tax, **kw):
    base = {"title": "Associate Software Engineer", "location": "Ahmedabad",
            "description": "0-1 yrs. Python, Django. Stipend ₹20,000 per month. 2026 batch. No bond."}
    base.update(kw)
    return l3_normalise.normalise_job(base, {"name": "Acme", "type": "product"}, cities, tax)


def test_filters_exclude_with_reasons(cities, tax, profile, cfg):
    cases = {
        "batch": _norm(cities, tax, description="Freshers. 2024 batch only. Python."),
        "bond": _norm(cities, tax, description="Freshers. 2 year service agreement. Python."),
        "city": _norm(cities, tax, location="Jaipur"),
        "relocation": _norm(cities, tax, location="Bengaluru"),
        "remote": _norm(cities, tax, location="Remote"),
        "experience": _norm(cities, tax, description="4-6 years. Python"),
        "stipend": _norm(cities, tax, description="Freshers. Stipend ₹5,000 per month. Python"),
        "deal_breaker": _norm(cities, tax, description="Freshers. Night shift. Python."),
        "percent": _norm(cities, tax, description="Freshers. 85% throughout required. Python."),
    }
    for code, n in cases.items():
        ex, _ = l5_filters.apply_filters(n, profile, cities, cfg)
        assert code in {e["code"] for e in ex}, (code, ex)
    ex, _ = l5_filters.apply_filters(_norm(cities, tax), profile, cities, cfg)
    assert ex == []


def test_blocklist_and_multicity_best_tier(cities, tax, profile, cfg):
    p = {**profile, "blocklist": ["acme"]}
    assert "blocklist" in {e["code"] for e in l5_filters.apply_filters(_norm(cities, tax), p, cities, cfg)[0]}
    n = _norm(cities, tax, location="Bengaluru / Pune / Ahmedabad")
    assert l5_filters.job_tier(n, profile, cities) == "A"
    assert l5_filters.apply_filters(n, profile, cities, cfg)[0] == []


def test_score_has_written_breakdown_that_sums(cities, tax, profile, cfg):
    b = l6_scoring.score_job(_norm(cities, tax), profile, cities, cfg, T0)
    assert set(b["components"]) == {"skills", "fresher_friendly", "city", "learning", "pay", "terms", "freshness"}
    assert b["score"] == round(sum(c["points"] for c in b["components"].values()))
    assert all(c["reason"] for c in b["components"].values())
    assert 0 <= b["score"] <= 100 and sum(c["weight"] for c in b["components"].values()) == 100


def test_score_ordering_city_and_bond(cities, tax, profile, cfg):
    a = l6_scoring.score_job(_norm(cities, tax), profile, cities, cfg, T0)["score"]
    b = l6_scoring.score_job(_norm(cities, tax, location="Surat"), profile, cities, cfg, T0)["score"]
    c = l6_scoring.score_job(_norm(cities, tax, description="0-1 yrs Python, Django. 1 year bond."), profile, cities, cfg, T0)["score"]
    assert a > b and a > c


def test_trust_signs_carry_evidence(cities, tax):
    n = _norm(cities, tax, title="Python Intern", description="Unpaid. Certificate will be provided. Registration fee of ₹1,500. "
                                                              "WhatsApp us or mail hr.jobs@gmail.com. Walk-in drive Saturday.")
    codes = {s["code"] for s in l7_trust.trust_signs(n, "2026-01-01T00:00:00+00:00", T0)}
    assert {"fee", "unpaid", "free_email", "walk_in", "ghost_age"} <= codes
    assert all(s["evidence"] for s in l7_trust.trust_signs(n, None, T0))
    assert l7_trust.trust_signs(_norm(cities, tax), None, T0) == []


# ---------------------------------------------------------------- Today + memory rules
def _today(conn, cfg, now, **kw):
    return l9_action.today(conn, cfg, now, **kw)


def test_today_shows_only_good_unactioned_leads_and_explains(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    items = _today(conn, cfg, T0, mark=False)
    titles = {i["title"] for i in items}
    assert "Associate Software Engineer (Python) - 2025/2026 Batch" in titles
    assert "Senior Backend Engineer" not in titles and "Software Engineer Trainee" not in titles
    assert all(i["why"] and i["score"] >= cfg["scoring"]["min_score"] for i in items)
    assert items == sorted(items, key=lambda d: -d["score"])
    excl = {e["title"]: e["reasons"] for e in l9_action.excluded(conn)}
    assert any("bond" in r for r in excl["Software Engineer Trainee"])      # filtered, with a reason


def test_applied_job_never_reappears_and_company_is_hidden_then_released(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    top = _today(conn, cfg, T0, mark=False)[0]
    l9_action.set_status(conn, top["fingerprint"], "applied", T0, cfg)
    for days in (0, 1, 30, 200):
        assert top["fingerprint"] not in {i["fingerprint"] for i in _today(conn, cfg, T0 + timedelta(days=days), mark=False)}
    # other Nimbus roles: hidden for 90 days (unless strong), visible after
    nimbus = lambda items: [i for i in items if i["company"] == "Nimbus Demo Systems"]
    soon = nimbus(_today(conn, cfg, T0 + timedelta(days=10), mark=False))
    assert all(i["note"] and i["score"] >= cfg["scoring"]["strong_score"] for i in soon)
    later = nimbus(_today(conn, cfg, T0 + timedelta(days=91), mark=False))
    assert len(later) >= len(soon) and top["fingerprint"] not in {i["fingerprint"] for i in later}


@pytest.mark.parametrize("mode,hidden", [("role", False), ("forever", True)])
def test_applied_company_modes(demo_env, cfg, profile, mode, hidden):
    tmp, conn = demo_env
    cfg["suppression"]["applied_company_mode"] = mode
    scan(conn, cfg, profile, tmp / "cache", T0)
    items = _today(conn, cfg, T0, mark=False)
    nim = [i for i in items if i["company"] == "Nimbus Demo Systems"]
    l9_action.set_status(conn, nim[0]["fingerprint"], "applied", T0, cfg)
    others = [i for i in _today(conn, cfg, T0 + timedelta(days=1), mark=False) if i["company"] == "Nimbus Demo Systems"]
    assert (others == []) is hidden or (mode == "forever" and others == [])
    if mode == "role":
        assert len(others) == len(nim) - 1


def test_skip_and_snooze(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    a, b = _today(conn, cfg, T0, mark=False)[:2]
    l9_action.skip(conn, a["fingerprint"], "wrong_stack", T0)
    l9_action.snooze(conn, b["fingerprint"], 3, T0)
    ids = lambda d: {i["fingerprint"] for i in _today(conn, cfg, T0 + timedelta(days=d), mark=False)}
    assert a["fingerprint"] not in ids(1) and b["fingerprint"] not in ids(1)
    assert b["fingerprint"] in ids(4) and a["fingerprint"] not in ids(400)       # snooze ends; skip is permanent
    with pytest.raises(ValueError):
        l9_action.skip(conn, a["fingerprint"], "because", T0)
    assert conn.execute("SELECT reason FROM actions WHERE kind='skip'").fetchone()[0] == "wrong_stack"


def test_shown_but_ignored_reappears_once_after_7_days_then_stops(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    first = _today(conn, cfg, T0)                                   # shown (marked)
    assert first
    assert _today(conn, cfg, T0 + timedelta(days=3)) == []          # not again within 7 days
    again = _today(conn, cfg, T0 + timedelta(days=8))
    assert {i["fingerprint"] for i in again} == {i["fingerprint"] for i in first} and all(i["reappeared"] for i in again)
    assert _today(conn, cfg, T0 + timedelta(days=40)) == []         # one reminder only


def test_followup_is_scheduled_after_apply(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    fp = _today(conn, cfg, T0, mark=False)[0]["fingerprint"]
    l9_action.set_status(conn, fp, "applied", T0, cfg)
    assert not l9_action.tracker(conn, T0 + timedelta(days=2))[0]["followup_due"]
    assert l9_action.tracker(conn, T0 + timedelta(days=6))[0]["followup_due"]


def test_applied_job_that_closes_shows_in_tracker_not_suggestions(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    fp = conn.execute("SELECT fingerprint FROM jobs WHERE ext_id='103'").fetchone()[0]
    l9_action.set_status(conn, fp, "applied", T0, cfg)
    demo_mod.prime_cache(tmp / "cache", day=2)
    scan(conn, cfg, profile, tmp / "cache", T0 + timedelta(days=8))
    tr = l9_action.tracker(conn, T0 + timedelta(days=8))
    assert tr[0]["posting"] == "closed"
    assert fp not in {i["fingerprint"] for i in _today(conn, cfg, T0 + timedelta(days=8), mark=False)}


# ---------------------------------------------------------------- scheduler
class Boom(Adapter):
    name = "boom"
    hosts = ("x.example",)
    def collect(self, fetcher, company, prev=None):
        raise RuntimeError("site exploded")


class Slow(Adapter):
    name = "slow"
    hosts = ("x.example",)
    def collect(self, fetcher, company, prev=None):
        time.sleep(1.5)
        return Collected([])


class Ok(Adapter):
    name = "okay"
    hosts = ("x.example",)
    calls: list = []
    def collect(self, fetcher, company, prev=None):
        Ok.calls.append(company["name"])
        return Collected([RawJob(ext_id="1", title="Junior Python Developer", location="Ahmedabad", description="0-1 yrs Python")])


def _add(conn, name, ats, prio="normal"):
    conn.execute("INSERT INTO companies(name,ats,ats_token,city,priority) VALUES(?,?,?,?,?)", (name, ats, "t", "Ahmedabad", prio))
    conn.commit()


def test_one_failing_site_does_not_block_the_run(conn, cfg, profile, tmp_path):
    _add(conn, "Bad", "boom", "watch")
    _add(conn, "Good", "okay")
    Ok.calls.clear()
    s = runner.run_scan(conn, cfg, profile, None, T0, adapters={"boom": Boom(), "okay": Ok()})
    assert (s.checked, s.failed, s.new) == (2, 1, 1) and Ok.calls == ["Good"]
    assert "1 failed" in s.text and s.failures[0]["company"] == "Bad"


def test_per_company_timeout(conn, cfg, profile):
    cfg["scheduler"]["per_company_timeout_s"] = 0.2
    _add(conn, "Sloth", "slow")
    t = time.time()
    s = runner.run_scan(conn, cfg, profile, None, T0, adapters={"slow": Slow()})
    assert time.time() - t < 1.2 and s.failed == 1 and "timed out" in s.failures[0]["error"]


def test_circuit_breaker_pauses_then_lists_needs_attention(conn, cfg, profile):
    _add(conn, "Bad", "boom")
    ad = {"boom": Boom()}
    now = T0
    for _ in range(3):
        runner.run_scan(conn, cfg, profile, None, now, adapters=ad, only="Bad")
        now += timedelta(days=1)
    row = conn.execute("SELECT * FROM companies WHERE name='Bad'").fetchone()
    assert row["fail_count"] == 3 and row["paused_until"]
    # paused: a normal run skips it entirely
    s = runner.run_scan(conn, cfg, profile, None, now, adapters=ad)
    assert s.checked == 0
    att = runner.needs_attention(conn, now)
    assert att[0]["company"] == "Bad" and att[0]["paused"] and "site exploded" in att[0]["last_error"]
    # after the pause it is tried again
    s = runner.run_scan(conn, cfg, profile, None, now + timedelta(days=10), adapters=ad)
    assert s.checked == 1


def test_daily_budget_and_priority_order(conn, cfg, profile):
    for i in range(5):
        _add(conn, f"Q{i}", "okay", "quiet")
    _add(conn, "Watched", "okay", "watch")
    Ok.calls.clear()
    s = runner.run_scan(conn, cfg, profile, None, T0, budget=3, adapters={"okay": Ok()})
    assert s.checked == 3 and Ok.calls[0] == "Watched"
    # a quiet company is next due a month later, a watched one tomorrow
    due = {r["name"]: r["next_due"] for r in conn.execute("SELECT name,next_due FROM companies WHERE next_due IS NOT NULL")}
    assert due["Watched"].startswith("2026-11-30")


def test_interrupted_run_resumes_without_redoing_work(conn, cfg, profile):
    class Interrupting(Ok):
        name = "intr"
        def collect(self, fetcher, company, prev=None):
            if company["name"] == "B":
                raise KeyboardInterrupt
            return super().collect(fetcher, company, prev)
    for n in "ABC":
        _add(conn, n, "intr")
    Ok.calls.clear()
    with pytest.raises(KeyboardInterrupt):
        runner.run_scan(conn, cfg, profile, None, T0, adapters={"intr": Interrupting()})
    assert conn.execute("SELECT status FROM runs").fetchone()[0] == "interrupted"
    assert Ok.calls == ["A"]
    class Fine(Ok):
        name = "intr"
    Ok.calls.clear()
    s = runner.run_scan(conn, cfg, profile, None, T0, adapters={"intr": Fine()})
    assert s.resumed and sorted(Ok.calls) == ["B", "C"]                  # A is not fetched again
    assert conn.execute("SELECT status FROM runs").fetchone()[0] == "done"
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1


def test_demo_companies_never_go_online(conn, cfg, profile, tmp_path):
    from jobscout.cli import upsert_company
    for c in demo_mod.demo_companies():
        upsert_company(conn, c, "demo")

    class Spy:
        requests_made = 0
        def get(self, *a, **k):
            raise AssertionError("network used for a demo company")
    s = runner.run_scan(conn, cfg, profile, Spy(), T0, offline=False)
    assert s.checked == 0
