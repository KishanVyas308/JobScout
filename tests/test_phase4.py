"""Phase 4: feedback loop, skill gaps, project mapping, resume check, weekly report, pack checker, local-model extra."""
from __future__ import annotations

import io
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from jobscout import gaps, guards, packcheck, report
from jobscout.cli import main
from jobscout.config import data_dir
from jobscout.dashboard.app import create_app
from jobscout.extras import ollama
from jobscout.layers import l9_action, l10_feedback
from jobscout.packs import Taxonomy
from jobscout.scheduler import runner

from conftest import T0, offline_fetcher


def scan(conn, cfg, profile, cache, now):
    return runner.run_scan(conn, cfg, profile, offline_fetcher(cache, conn, cfg), now, offline=True)


def rescore(conn, cfg, profile, cities, now=T0):
    runner.evaluate_all(conn, profile, cities, cfg, now)
    conn.commit()


def lead(conn, title):
    return conn.execute("SELECT fingerprint FROM jobs WHERE title=?", (title,)).fetchone()[0]


def score_of(conn, fp):
    return conn.execute("SELECT score FROM evaluations WHERE fingerprint=?", (fp,)).fetchone()[0]


def adjustments(conn, fp):
    return json.loads(conn.execute("SELECT breakdown FROM evaluations WHERE fingerprint=?", (fp,)).fetchone()[0])["adjustments"]


# ---------------------------------------------------------------- feedback loop
def _skip_n_backend(conn, cfg, n, now=T0):
    """Skip n distinct backend-family roles for the wrong stack."""
    rows = conn.execute("SELECT fingerprint, data FROM jobs").fetchall()
    done = 0
    for r in rows:
        if json.loads(r["data"])["role_family"] == "backend" and done < n:
            l9_action.skip(conn, r["fingerprint"], "wrong_stack", now)
            done += 1
    assert done == n


def test_one_or_two_skips_change_nothing(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    before = {r[0]: r[1] for r in conn.execute("SELECT fingerprint, score FROM evaluations")}
    _skip_n_backend(conn, cfg, 2)
    rescore(conn, cfg, profile, cities)
    assert {r[0]: r[1] for r in conn.execute("SELECT fingerprint, score FROM evaluations")} == before


def test_three_skips_lower_similar_roles_with_a_visible_reason(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    # pick a backend role that was NOT skipped to observe
    backend = [r for r in conn.execute("SELECT fingerprint, data FROM jobs") if json.loads(r["data"])["role_family"] == "backend"]
    assert len(backend) >= 4
    watched = backend[-1]["fingerprint"]
    before = score_of(conn, watched)
    for r in backend[:3]:
        l9_action.skip(conn, r["fingerprint"], "wrong_stack", T0)
    rescore(conn, cfg, profile, cities)
    after = score_of(conn, watched)
    assert after < before
    adj = adjustments(conn, watched)
    assert adj and adj[0]["label"] == "feedback" and "3" in adj[0]["reason"] and adj[0]["points"] < 0
    # the written breakdown shows it, and the component weights are untouched
    ev = l9_action.explain_lead(conn, watched)
    assert any(w.startswith("feedback:") for w in ev["why"])
    assert after == max(0, min(100, before + sum(a["points"] for a in adj)))


def test_feedback_is_capped_and_never_touches_hard_filters(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    passed_before = {r[0] for r in conn.execute("SELECT fingerprint FROM evaluations WHERE passed=1")}
    for r in conn.execute("SELECT fingerprint FROM jobs").fetchall():
        for reason in ("wrong_stack", "wrong_city", "service_company"):
            conn.execute("INSERT INTO actions(fingerprint,kind,reason,at) VALUES(?,?,?,?)", (r[0], "skip", reason, "2026-11-29T09:00:00+00:00"))
    conn.commit()
    rescore(conn, cfg, profile, cities)
    for fp, in conn.execute("SELECT fingerprint FROM evaluations"):
        assert sum(a["points"] for a in adjustments(conn, fp)) >= l10_feedback.CAP_NEG
    assert {r[0] for r in conn.execute("SELECT fingerprint FROM evaluations WHERE passed=1")} == passed_before


def test_saving_and_applying_nudges_similar_roles_up(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    backend = [r["fingerprint"] for r in conn.execute("SELECT fingerprint, data FROM jobs") if json.loads(r["data"])["role_family"] == "backend"]
    watched = backend[-1]
    before = score_of(conn, watched)
    for fp in backend[:2]:
        l9_action.set_status(conn, fp, "saved", T0, cfg)
    rescore(conn, cfg, profile, cities)
    adj = adjustments(conn, watched)
    assert score_of(conn, watched) >= before and any(a["points"] > 0 for a in adj)


def test_reset_forgets_and_disabled_flag_is_respected(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    _skip_n_backend(conn, cfg, 4)
    rescore(conn, cfg, profile, cities)
    assert any(adjustments(conn, fp) for fp, in conn.execute("SELECT fingerprint FROM evaluations"))
    l10_feedback.reset(conn, "2026-11-29T10:00:00+00:00")
    rescore(conn, cfg, profile, cities)
    assert not any(adjustments(conn, fp) for fp, in conn.execute("SELECT fingerprint FROM evaluations"))
    cfg["feedback"]["enabled"] = False
    l10_feedback.reset(conn, "2000-01-01T00:00:00+00:00")
    rescore(conn, cfg, profile, cities)
    assert not any(adjustments(conn, fp) for fp, in conn.execute("SELECT fingerprint FROM evaluations"))


def test_filter_suggestions_are_suggestions_only(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    rows = conn.execute("SELECT fingerprint FROM jobs WHERE data LIKE '%\"stipend\": {%' OR data LIKE '%\"ctc\": {%'").fetchall()
    for r in rows[:4]:
        l9_action.skip(conn, r[0], "low_pay", T0)
    profile["pay"]["min_ctc_annual"] = 100000
    profile["pay"]["min_stipend_monthly"] = 1000
    fb = l10_feedback.learn(conn, profile)
    sug = l10_feedback.suggestions(fb, profile)
    assert sug and sug[0]["kind"] == "low_pay" and sug[0]["edit"]["to"] > sug[0]["edit"]["from"]
    assert profile["pay"]["min_ctc_annual"] == 100000 and profile["pay"]["min_stipend_monthly"] == 1000     # untouched
    # contradictory preference: an accepted city that you keep skipping is flagged, not removed
    p2 = {**profile, "location": {**profile["location"], "accepted_cities": ["Vadodara"]}}
    fb2 = {"neg": {k: __import__("collections").Counter() for k in ("company_type", "role_family", "city", "skill")}, "pos": {}, "reasons": {}, "skipped": []}
    fb2["neg"]["city"]["Vadodara"] = 3
    s2 = l10_feedback.suggestions(fb2, p2)
    assert s2[0]["edit"] == {"path": "location.accepted_cities", "remove": "Vadodara"} and p2["location"]["accepted_cities"] == ["Vadodara"]


def test_feedback_cli_show_reset_and_rescore(tmp_path, capsys):
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); main(["--home", h, "scan", "--offline"]); capsys.readouterr()
    main(["--home", h, "--json", "feedback", "show"])
    out = json.loads(capsys.readouterr().out)
    assert out["enabled"] is True and out["thresholds"]["skips_needed"] == 3 and out["suggestions"] == []
    assert main(["--home", h, "--json", "rescore"]) == 0 and json.loads(capsys.readouterr().out)["rescored"] > 0
    assert main(["--home", h, "feedback", "reset"]) == 0


# ---------------------------------------------------------------- readiness, gaps, projects, resume
def test_readiness_counts_only_skills_you_really_have(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    top = l9_action.today(conn, cfg, T0, mark=False)[0]
    assert 0 <= top["readiness"] <= 100
    assert top["title"].startswith("Associate Software Engineer (Python)") and top["readiness"] == 60    # 4 of 5 match, but PostgreSQL is only a skill to grow into, so 3 of 5 count


def test_gap_report_ranks_by_demand_and_attaches_plans(demo_env, cfg, profile, cities):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    r = gaps.gap_report(conn, profile, cfg, top=3)
    assert r["leads_considered"] >= 5 and 1 <= len(r["gaps"]) <= 3
    weights = [g["weight"] for g in r["gaps"]]
    assert weights == sorted(weights, reverse=True)
    g0 = r["gaps"][0]
    assert g0["leads"] >= 1 and g0["examples"] and g0["plan"]["week1"] and g0["plan"]["deliverable"]
    have = {s["name"] for s in profile["skills"]}
    assert all(g["skill"] not in have for g in r["gaps"])             # a gap is never something you already list


def test_gap_report_excludes_skipped_and_applied_roles(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    n0 = gaps.gap_report(conn, profile, cfg)["leads_considered"]
    fp = gaps.good_leads(conn, cfg)[0]["fingerprint"]
    l9_action.skip(conn, fp, "other", T0)
    assert gaps.gap_report(conn, profile, cfg)["leads_considered"] == n0 - 1


def test_plan_prefers_a_base_you_have_and_every_idea_is_well_formed():
    p = {"skills": [{"name": "Python", "level": "project"}]}
    assert "Python" in gaps.plan_for("FastAPI", p)["builds_on_what_you_have"]
    assert gaps.plan_for("FastAPI", {"skills": []})["builds_on_what_you_have"] == []
    assert gaps.plan_for("Not A Skill", p) is None
    assert packcheck.check([data_dir() / "packs" / "taxonomy" / "skills.yaml", data_dir() / "packs" / "taxonomy" / "project_ideas.yaml"]) == []


def test_project_to_job_mapping(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    fp = lead(conn, "Associate Software Engineer (Python) - 2025/2026 Batch")
    norm = json.loads(conn.execute("SELECT data FROM jobs WHERE fingerprint=?", (fp,)).fetchone()[0])
    m = gaps.project_map(norm, profile)
    assert m["covered_by_projects"]["Python"] == ["Library Manager"] and "Django" in m["covered_by_projects"]
    assert "REST API" in m["not_shown_in_any_project"] and "Git" in m["not_shown_in_any_project"]


def test_resume_check_shows_but_never_rewrites_and_separates_claims_from_gaps(demo_env, cfg, profile, tmp_path):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    resume = "Skills: Python, Django, SQL, Git, HTML"
    r = gaps.resume_check(resume, conn, profile, cfg)
    assert set(r["in_resume"]) >= {"Python", "Django", "SQL", "Git", "HTML"}
    assert "CSS" in r["you_list_these_in_your_profile_but_the_resume_does_not_mention_them"]
    assert "Selenium" in r["wanted_by_your_leads_but_not_in_your_profile"]
    assert "Selenium" not in r["wanted_by_your_leads_and_in_your_profile_but_missing_from_resume"]    # you do not have it
    assert "only if it is true" in r["note"]


def test_gaps_projects_and_resume_cli(tmp_path, capsys):
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); main(["--home", h, "scan", "--offline"]); capsys.readouterr()
    assert main(["--home", h, "--json", "gaps", "--top", "2"]) == 0
    assert len(json.loads(capsys.readouterr().out)["gaps"]) == 2
    main(["--home", h, "--json", "today", "--no-scan", "--peek"])
    lid = json.loads(capsys.readouterr().out)["leads"][0]["id"]
    assert main(["--home", h, "--json", "projects", lid]) == 0
    assert "covered_by_projects" in json.loads(capsys.readouterr().out)
    cv = tmp_path / "cv.txt"
    cv.write_text("Python Django")
    assert main(["--home", h, "--json", "resume-check", str(cv)]) == 0
    assert "in_resume" in json.loads(capsys.readouterr().out)
    assert cv.read_text() == "Python Django"                                  # never rewritten


# ---------------------------------------------------------------- weekly report
def test_weekly_report_counts_and_labels_itself_as_your_own_data(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    l9_action.skip(conn, gaps.good_leads(conn, cfg)[0]["fingerprint"], "low_pay", T0)
    d = report.build(conn, cfg, T0 + timedelta(days=1))
    assert d["scans"] == 1 and d["new_roles_seen"] == 21 and d["new_passing_filters"] + d["new_filtered_out"] == 21
    assert d["you_skipped"] == {"low_pay": 1} and d["top_filter_reasons"][0][0] == "experience"
    assert d["stated_ctc_annual"]["n"] > 0 and d["stated_ctc_annual"]["median"] > 0
    md = report.markdown(d)
    assert "not the job market" in md and "only" in md                       # medians state how few roles back them


def test_weekly_report_window_excludes_old_activity(demo_env, cfg, profile):
    tmp, conn = demo_env
    scan(conn, cfg, profile, tmp / "cache", T0)
    assert report.build(conn, cfg, T0 + timedelta(days=30))["new_roles_seen"] == 0


def test_report_cli_writes_files_and_respects_discreet(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "scan", "--offline"]); capsys.readouterr()
    assert main(["--home", str(h), "report"]) == 0 and list((h / "digests").glob("weekly-*.md")) and list((h / "digests").glob("weekly-*.html"))
    sw = tmp_path / "s"
    main(["--home", str(sw), "demo", "--mode", "switcher"]); main(["--home", str(sw), "scan", "--offline"])
    p = sw / "profile.yaml"
    p.write_text(p.read_text().replace("discreet: false", "discreet: true"))
    assert main(["--home", str(sw), "report"]) == 2
    assert not (sw / "digests").exists() or not list((sw / "digests").glob("weekly-*"))


# ---------------------------------------------------------------- contributor tooling
def test_bundled_packs_pass_the_checker(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "pack", "check"]) == 0


def write(tmp, name, text):
    p = tmp / name
    p.write_text(text)
    return p


def test_city_checker_catches_collisions_and_missing_fields(tmp_path):
    p = write(tmp_path, "x.yaml", "cities:\n  - {name: Aville, aliases: [Bee]}\n  - {name: Bville, state: S, aliases: [Bee]}\n  - {state: S}\n"
                                   "  - {name: Cville, state: S, rent_1bhk: 9000}\n")
    e = "\n".join(packcheck.check([p]))
    assert "needs a state" in e and "alias 'Bee' also belongs" in e and "needs a name" in e and "rent" in e


def test_company_checker_rules(tmp_path):
    hdr = ",".join(packcheck.COMPANY_FIELDS) + "\n"
    ok = write(tmp_path, "ok.csv", hdr + "Acme,https://acme.example,,greenhouse,acme,Surat,product,normal\n")
    assert packcheck.check([ok]) == []
    bad = write(tmp_path, "bad.csv", hdr + "A,ftp://a,,greenhouse,,Surat,wizard,often\nA,,,careers,,Surat,product,\n"
                                          "Contact me@x.com,,,remotive,,Surat,,\nB,,,mystery,t,Surat,,\n")
    e = "\n".join(packcheck.check([bad]))
    for needle in ("must be http", "needs ats_token", "not one of", "priority must be", "duplicate name", "careers needs careers_url",
                   "email or phone", "feeds are enabled", "unknown ats"):
        assert needle in e, needle
    assert "header must be" in "\n".join(packcheck.check([write(tmp_path, "h.csv", "name,city\nA,B\n")]))


def test_checker_reports_invalid_yaml_instead_of_crashing(tmp_path):
    p = write(tmp_path, "project_ideas.yaml", "projects:\n  Docker:\n    week1: Use this: that\n")
    assert "invalid YAML" in "\n".join(packcheck.check([p]))
    t = write(tmp_path, "skills.yaml", "skills: [unclosed\n")
    assert "invalid YAML" in "\n".join(packcheck.check([t]))


def test_taxonomy_checker_flags_alias_collision_and_symbols_stay_distinct(tmp_path):
    p = write(tmp_path, "skills.yaml", "skills:\n  Alpha: {aliases: [shared]}\n  Beta: {aliases: [shared]}\nrole_families:\n  - {family: f, keywords: ['(']}\n")
    e = "\n".join(packcheck.check([p]))
    assert "used by both" in e and "bad regex" in e
    t = Taxonomy.load()                      # regression: C, C++ and C# used to collapse into one key
    assert [t.canon(x) for x in ("C", "C++", "c#")] == ["C", "C++", "C#"]
    assert t.canon("dotnet") == ".NET" and t.canon("reactjs") == "React"


# ---------------------------------------------------------------- optional local-model extra
def test_rephrase_only_talks_to_loopback_and_sends_no_credentials():
    for bad in ("http://example.com:11434", "http://192.168.1.5:11434", "http://8.8.8.8"):
        with pytest.raises(ValueError):
            ollama.rephrase("t", "c", ["x"], base_url=bad)
    seen = {}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"response": "  It fits because you know Python.  "}).encode()

    def opener(req, timeout=None):
        seen["url"], seen["headers"] = req.full_url, {k.lower() for k in req.headers}
        seen["body"] = json.loads(req.data)
        return R()

    out = ollama.rephrase("QA Trainee", "Acme", ["skills: 20/25 — 3 of 4 match"], opener=opener)
    assert out == "It fits because you know Python." and seen["url"] == "http://127.0.0.1:11434/api/generate"
    assert seen["headers"] <= {"content-type"} and seen["body"]["stream"] is False
    assert "score" in seen["body"]["prompt"].lower()                          # the prompt forbids inventing a number


def test_rephrase_failure_is_graceful_and_score_is_never_model_derived(tmp_path, capsys):
    h = str(tmp_path / "h")
    main(["--home", h, "demo"]); main(["--home", h, "scan", "--offline"]); capsys.readouterr()
    main(["--home", h, "--json", "today", "--no-scan", "--peek"])
    lead0 = json.loads(capsys.readouterr().out)["leads"][0]
    # port 9 is closed: the model is "not running"
    assert main(["--home", h, "--json", "explain", lead0["id"], "--rephrase", "--ollama-url", "http://127.0.0.1:9"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["rephrased"] is None and "Ollama" in d["rephrase_error"] and d["score"] == lead0["score"]
    assert main(["--home", h, "explain", lead0["id"], "--rephrase", "--ollama-url", "http://example.com"]) == 0
    assert "rephrase unavailable" in capsys.readouterr().out


def test_core_never_imports_the_extra_and_audit_covers_it():
    root = Path(__file__).resolve().parents[1] / "src" / "jobscout"
    for f in root.rglob("*.py"):
        if f.parts[-2] == "extras" or f.name == "cli.py":
            continue
        assert "extras" not in f.read_text() or f.name in ("guards.py",), f"core module {f.name} references extras"
    assert root / "extras" / "ollama.py" in guards.audited_files() and guards.audit_sources() == []
    assert "extras" in (root / "cli.py").read_text()                          # imported lazily, only inside `explain --rephrase`


# ---------------------------------------------------------------- dashboard
def test_dashboard_gaps_and_feedback_pages(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "scan", "--offline"]); capsys.readouterr()
    c = create_app(h, now_fn=lambda: T0).test_client()
    g = c.get("/gaps").get_data(as_text=True)
    assert "Two-week project" in g and "only if it is true" in g
    f = c.get("/feedback").get_data(as_text=True)
    assert "never changed automatically" in f and "Suggested filter edits" in f
    assert 'href="/gaps"' in c.get("/more").get_data(as_text=True)
