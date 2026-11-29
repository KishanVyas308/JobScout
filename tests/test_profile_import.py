"""Smart setup: the AI prompt, the JSON importer, the setup page, the CLI, and the white-only theme."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest

from jobscout import profile_import as pi
from jobscout.cli import main
from jobscout.config import data_dir
from jobscout.dashboard.app import create_app
from jobscout.layers import l0_profile

from conftest import T0

ROOT = Path(__file__).resolve().parents[1]
FX = data_dir() / "fixtures" / "demo"


def parse(d):
    return pi.parse_profile(d if isinstance(d, str) else json.dumps(d))


def err_paths(res):
    return {e["path"] for e in res["errors"]}


# ---------------------------------------------------------------- the format round-trips with the real profile
def test_example_files_are_valid_and_match_the_code():
    for name in ("profile.example.json", "profile.example.switcher.json"):
        res = parse((FX / name).read_text())
        assert res["errors"] == [], (name, res["errors"])
        assert l0_profile.validate(res["profile"]) == []
    assert json.loads((FX / "profile.example.json").read_text()) == pi.EXAMPLE


def test_clean_example_becomes_the_same_profile_the_form_would_build():
    p = parse(pi.EXAMPLE)["profile"]
    assert p["education"]["graduation_year"] == 2026 and p["location"]["home_city"] == "Ahmedabad"
    assert {"name": "Python", "level": "project"} in p["skills"] and p["grow_into"] == ["Docker", "AWS"]
    assert p["pay"]["min_ctc_annual"] == 240000 and p["bond"]["max_months"] == 0 and p["remote"]["opt_in"] is False
    assert p["projects"][0]["skills"] == ["Python", "Django", "SQL"]


def test_imported_profile_actually_drives_scoring(demo_env, cfg, cities):
    from jobscout.scheduler import runner
    from jobscout.layers import l9_action
    tmp, conn = demo_env
    prof = parse(pi.EXAMPLE)["profile"]
    s = runner.run_scan(conn, cfg, prof, __import__("conftest").offline_fetcher(tmp / "cache", conn, cfg), T0, offline=True)
    assert s.new == 21 and len(l9_action.today(conn, cfg, T0, mark=False)) >= 5


# ---------------------------------------------------------------- forgiving about chatbot output
MESSY = '''Great, here is your profile!

```json
{
  "mode": "Fresher",
  "education": {"degree": "B.Tech", "stream": "CSE", "graduation_year": "2026", "cgpa": "7.8", "backlogs": "0"},
  "targets": {"role_families": ["Full-Stack", "back end", "QA Testing", "Data Science"]},
  "skills": ["Python:project", "React.js:learning", {"name": "sql", "level": "Comfortable"}, "Python:comfortable"],
  "location": {"home_city": "Baroda", "accepted_cities": ["Ahmedabad", "Ahemdabad"], "include_hubs": "yes"},
  "pay": {"min_stipend_monthly": "₹10,000", "min_ctc_annual": 300000},
  "company_types": ["IT services", "Product"],
  "deal_breakers": ["Night shift"],
  "favourite_colour": "green"
}
```
Let me know if you want changes!'''


def test_fences_chatter_and_sloppy_values_are_tidied():
    res = parse(MESSY)
    assert res["errors"] == []
    p = res["profile"]
    assert p["education"] == {"degree": "BE/BTech", "stream": "CSE", "graduation_year": 2026, "cgpa": 7.8, "backlogs": 0}
    assert p["targets"]["role_families"] == ["fullstack", "backend", "qa", "data_ml"]
    assert p["skills"] == [{"name": "Python", "level": "project"}, {"name": "React", "level": "learning"}, {"name": "SQL", "level": "comfortable"}]
    assert p["location"]["home_city"] == "Vadodara" and p["location"]["include_hubs"] is True       # Baroda -> Vadodara
    assert p["pay"]["min_stipend_monthly"] == 10000
    assert p["company_types"] == ["service", "product"] and p["deal_breakers"] == ["night_shift"]
    notes = {w["path"]: w["message"] for w in res["warnings"]}
    assert "favourite_colour" in notes and "corrected to Ahmedabad" in notes["location.accepted_cities[1]"]
    assert p["location"]["accepted_cities"] == ["Ahmedabad"]                                         # typo fixed, duplicate dropped


def test_extract_handles_braces_inside_strings_and_trailing_text():
    text = 'Here: {"mode":"fresher","education":{"stream":"C{S}E"}} thanks {not json}'
    assert json.loads(pi.extract_json_object(text))["education"]["stream"] == "C{S}E"
    assert pi.extract_json_object("no json at all") is None


# ---------------------------------------------------------------- every kind of mistake is explained by field
@pytest.mark.parametrize("text,needle", [
    ("", "nothing to import"),
    ("hello", "could not find a JSON object"),
    ('{"mode": "fresher",}', "not valid JSON"),
    ('{"mode": "fresher", "education": {"graduation_year": 2026}, "location": {"home_city": "Pune"}, "x": }', "not valid JSON"),
    ("[1, 2]", "could not find a JSON object"),
    ("x" * (pi.MAX_CHARS + 1), "too large"),
])
def test_unreadable_input_is_explained(text, needle):
    res = pi.parse_profile(text)
    assert res["profile"] is None and needle in res["errors"][0]["message"]


@pytest.mark.parametrize("patch,path,needle", [
    ({"mode": "student"}, "mode", "fresher"),
    ({"education": {"graduation_year": 1990}}, "education.graduation_year", "outside the allowed range"),
    ({"education": {"graduation_year": 2026, "cgpa": 11}}, "education.cgpa", "CGPA out of 10"),
    ({"education": {"graduation_year": 2026, "cgpa": "8.2/10"}}, "education.cgpa", "not a plain number"),
    ({"pay": {"min_ctc_annual": "3 LPA"}}, "pay.min_ctc_annual", "300000"),
    ({"pay": {"min_stipend_monthly": "15k per month"}}, "pay.min_stipend_monthly", "plain number"),
    ({"targets": {"role_families": ["wizard"]}}, "targets.role_families[0]", "Use one of"),
    ({"company_types": ["unicorn"]}, "company_types[0]", "Use one of"),
    ({"deal_breakers": ["weekends"]}, "deal_breakers[0]", "Use one of"),
    ({"skills": [{"name": "Python", "level": "expert"}]}, "skills[0].level", "Use one of"),
    ({"remote": {"opt_in": "maybe"}}, "remote.opt_in", "true or false"),
    ({"location": {"home_city": "Ahemdabad"}}, "location.home_city", "Did you mean Ahmedabad"),
    ({"location": {"home_city": ""}}, "location.home_city", "required"),
    ({"bond": {"max_months": -3}}, "bond.max_months", "outside the allowed range"),
    ({"education": "BTech"}, "education", "must be an object"),
])
def test_each_mistake_names_the_field_and_saves_nothing(patch, path, needle):
    base = json.loads(json.dumps(pi.EXAMPLE))
    for k, v in patch.items():
        base[k] = {**base.get(k, {}), **v} if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    res = parse(base)
    assert res["profile"] is None
    assert any(e["path"] == path and needle in e["message"] for e in res["errors"]), res["errors"]


def test_fresher_needs_a_graduation_year_and_cgpa_is_only_a_note():
    base = json.loads(json.dumps(pi.EXAMPLE))
    del base["education"]["graduation_year"], base["education"]["cgpa"]
    res = parse(base)
    assert "education.graduation_year" in err_paths(res)
    base["education"]["graduation_year"] = 2026
    res = parse(base)
    assert res["errors"] == [] and any(w["path"] == "education.cgpa" for w in res["warnings"])


def test_warnings_for_thin_or_odd_profiles():
    res = parse({"mode": "fresher", "education": {"graduation_year": 2026, "cgpa": 7}, "location": {"home_city": "Surat"},
                 "experience": {"work_months": 30}, "skills": ["Klingon:project"], "github": "https://github.com/abc/"})
    assert res["errors"] == []
    paths = {w["path"] for w in res["warnings"]}
    assert {"targets.role_families", "experience.work_months", "skills[0]"} <= paths and res["profile"]["github"] == "abc"


# ---------------------------------------------------------------- switcher mode
def test_switcher_needs_years_and_level_and_derives_depth():
    res = parse({"mode": "switcher", "location": {"home_city": "Pune"}, "skills": ["Python:project", "AWS:learning"], "switcher": {}})
    assert {"switcher.years_experience", "switcher.level"} <= err_paths(res)
    ok = parse({"mode": "switcher", "location": {"home_city": "Pune"}, "skills": ["Python:project", "AWS:learning"],
                "switcher": {"years_experience": "4", "level": "Mid", "expected_ctc_annual": "18,00,000"}})
    assert ok["errors"] == [], ok["errors"]
    sw = ok["profile"]["switcher"]
    assert sw["skills_depth"] == {"Python": 4, "AWS": 2} and sw["notice_days"] == 60 and sw["expected_ctc_annual"] == 1800000
    assert any(w["path"] == "switcher.skills_depth" for w in ok["warnings"])


def test_switcher_fields_are_ignored_with_a_note_for_freshers():
    base = json.loads(json.dumps(pi.EXAMPLE))
    base["switcher"] = {"years_experience": 5}
    res = parse(base)
    assert res["errors"] == [] and any(w["path"] == "switcher" for w in res["warnings"])


def test_full_switcher_example_loads_and_filters_like_the_demo(cities, tax, cfg):
    from jobscout.layers import l3_normalise, l5_filters
    prof = parse((FX / "profile.example.switcher.json").read_text())["profile"]
    assert prof["mode"] == "switcher" and prof["switcher"]["discreet"] is True
    n = l3_normalise.normalise_job({"title": "Staff Engineer", "location": "Ahmedabad", "description": "9+ years. Python."},
                                   {"name": "Acme"}, cities, tax)
    assert "experience" in {e["code"] for e in l5_filters.apply_filters(n, prof, cities, cfg)[0]}


# ---------------------------------------------------------------- the prompt
def test_prompt_asks_for_everything_the_profile_can_use_and_stays_in_sync():
    pr = pi.build_prompt()
    for family in l0_profile.ROLE_FAMILIES + l0_profile.COMPANY_TYPES + l0_profile.DEAL_BREAKERS + list(l0_profile.SKILL_LEVELS) + list(pi.LEVELS):
        assert family in pr, family
    for topic in ("resume", "ONLY about what is missing", "Never invent", "ONE JSON object", "no comments", "no trailing commas",
                  "3 LPA as 300000", "notice period", "bond", "relocate", "remote", "deal-breakers", "block", "phone number"):
        assert topic.lower() in pr.lower(), topic
    assert json.dumps(pi.EXAMPLE, indent=2, ensure_ascii=False) in pr
    # the example inside the prompt must itself import cleanly
    block = re.search(r"EXAMPLE \(a fresher[^\n]*\n(\{.*?\n\})\n\nEXAMPLE of the extra", pr, re.S).group(1)
    assert parse(block)["errors"] == []


def test_docs_contain_the_exact_prompt_and_every_field():
    doc = (ROOT / "docs" / "profile-json.md").read_text()
    assert pi.build_prompt().rstrip() in doc, "docs/profile-json.md is stale; regenerate it from build_prompt()"
    for field in ("education.graduation_year", "location.home_city", "switcher.expected_ctc_annual", "pay.learning_over_pay", "remote.opt_in",
                  "not used for scoring yet", "--from-json", "profile-prompt"):
        assert field in doc, field
    assert "docs/profile-json.md" in (ROOT / "README.md").read_text()


# ---------------------------------------------------------------- CLI
def test_cli_prompt_and_from_json(tmp_path, capsys, monkeypatch):
    h = str(tmp_path / "h")
    assert main(["--home", h, "profile-prompt"]) == 0
    assert capsys.readouterr().out.strip() == pi.build_prompt().strip()
    good = tmp_path / "p.json"
    good.write_text(json.dumps(pi.EXAMPLE))
    assert main(["--home", h, "init", "--from-json", str(good), "--check"]) == 0 and not (tmp_path / "h" / "profile.yaml").exists()
    assert main(["--home", h, "init", "--from-json", str(good)]) == 0
    assert l0_profile.load_profile(tmp_path / "h" / "profile.yaml")["location"]["home_city"] == "Ahmedabad"
    capsys.readouterr()
    bad = tmp_path / "bad.json"
    bad.write_text('{"mode": "fresher", "location": {"home_city": "Ahemdabad"}, "pay": {"min_ctc_annual": "3 LPA"}}')
    before = (tmp_path / "h" / "profile.yaml").read_text()
    assert main(["--home", h, "init", "--from-json", str(bad)]) == 2
    err = capsys.readouterr().err
    assert "Did you mean Ahmedabad" in err and "Nothing was saved" in err
    assert (tmp_path / "h" / "profile.yaml").read_text() == before                       # a bad import never overwrites a good profile
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(pi.EXAMPLE)))
    assert main(["--home", h, "init", "--from-json", "-", "--check"]) == 0


# ---------------------------------------------------------------- the setup page
def app_for(home):
    app = create_app(home, now_fn=lambda: T0)
    app.testing = True
    return app.test_client()


def token(c):
    return re.search(r'name="_token" value="([^"]+)"', c.get("/setup").get_data(as_text=True)).group(1)


def test_setup_page_shows_the_prompt_first_and_offers_a_download(tmp_path):
    c = app_for(tmp_path / "h")
    page = c.get("/setup").get_data(as_text=True)
    assert page.index("Fastest: let an AI fill this in") < page.index("Or fill it in yourself") < page.index("<h2>Education</h2>")
    assert 'id="prompt"' in page and "readonly" in page and "You are helping me set up JobScout" in page
    assert 'enctype="multipart/form-data"' in page and 'type="file"' in page and "Paste that JSON here" in page
    r = c.get("/profile-prompt.txt")
    assert r.status_code == 200 and r.mimetype == "text/plain" and "attachment" in r.headers["Content-Disposition"]
    assert r.get_data(as_text=True) == pi.build_prompt()


def test_pasting_json_saves_the_profile_and_moves_on(tmp_path):
    c = app_for(tmp_path / "h")
    r = c.post("/setup/json", data={"_token": token(c), "json_text": MESSY}, follow_redirects=True)
    body = r.get_data(as_text=True)
    assert "Profile imported" in body and "Add" in body and "looks like a typo" in body
    p = l0_profile.load_profile(tmp_path / "h" / "profile.yaml")
    assert p["location"]["home_city"] == "Vadodara" and p["education"]["degree"] == "BE/BTech"
    assert (tmp_path / "h" / "profile.yaml").stat().st_mode & 0o077 == 0


def test_uploading_a_json_file_works(tmp_path):
    c = app_for(tmp_path / "h")
    data = {"_token": token(c), "json_text": "", "file": (io.BytesIO(("﻿" + json.dumps(pi.EXAMPLE)).encode("utf-8")), "profile.json")}
    r = c.post("/setup/json", data=data, content_type="multipart/form-data")
    assert r.status_code == 302 and (tmp_path / "h" / "profile.yaml").exists()


def test_bad_json_shows_every_problem_keeps_the_text_and_saves_nothing(tmp_path):
    c = app_for(tmp_path / "h")
    bad = json.dumps({"mode": "fresher", "education": {"graduation_year": 2026, "cgpa": 12}, "location": {"home_city": "Ahemdabad"},
                      "pay": {"min_ctc_annual": "3 LPA"}})
    r = c.post("/setup/json", data={"_token": token(c), "json_text": bad})
    body = r.get_data(as_text=True)
    assert r.status_code == 200 and "Nothing was saved. Please fix 3 things" in body
    for needle in ("education.cgpa", "Did you mean Ahmedabad", "location.home_city", "pay.min_ctc_annual", "300000"):
        assert needle in body, needle
    assert "Ahemdabad" in body                                                  # what you pasted is still in the box
    assert not (tmp_path / "h" / "profile.yaml").exists()


def test_editing_replaces_the_profile_and_rescores(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "scan", "--offline"]); capsys.readouterr()
    c = app_for(h)
    page = c.get("/settings").get_data(as_text=True)
    assert "Replace my settings with this" in page
    alt = json.loads(json.dumps(pi.EXAMPLE))
    alt["location"]["home_city"] = "Surat"
    r = c.post("/setup/json", data={"_token": token(c), "json_text": json.dumps(alt)})
    assert r.status_code == 302 and l0_profile.load_profile(h / "profile.yaml")["location"]["home_city"] == "Surat"
    assert "Surat" in c.get("/").get_data(as_text=True)                         # scores were recomputed for the new city


def test_import_needs_csrf_and_the_right_host(tmp_path):
    c = app_for(tmp_path / "h")
    assert c.post("/setup/json", data={"json_text": "{}"}).status_code == 400
    assert c.post("/setup/json", data={"_token": token(c), "json_text": "{}"}, headers={"Host": "evil.example"}).status_code == 400


def test_discreet_mode_never_shows_the_ai_prompt(tmp_path, capsys):
    sw = tmp_path / "s"
    main(["--home", str(sw), "init", "--from-json", str(FX / "profile.example.switcher.json")]); capsys.readouterr()
    page = app_for(sw).get("/settings").get_data(as_text=True)
    assert "JobScout" not in page and 'id="prompt"' not in page and "Fastest: let an AI" not in page


# ---------------------------------------------------------------- white theme only
def test_the_whole_app_and_site_are_white_only():
    css = (ROOT / "src/jobscout/dashboard/static/style.css").read_text()
    assert "prefers-color-scheme" not in css and "color-scheme:only light" in css and "--paper:#FFFFFF" in css
    assert 'name="color-scheme" content="only light"' in (ROOT / "src/jobscout/dashboard/templates/base.html").read_text()
    for page in (ROOT / "site" / "index.html", ROOT / "site" / "404.html"):
        t = page.read_text()
        assert "prefers-color-scheme" not in t and "color-scheme:only light" in t and "--paper:#FFFFFF" in t


def test_no_confusing_note_on_a_field_that_already_has_an_error():
    res = parse({"mode": "fresher", "education": {"graduation_year": 2026, "cgpa": 12}, "location": {"home_city": "Pune"}})
    assert any(e["path"] == "education.cgpa" for e in res["errors"])
    assert not any(w["path"] == "education.cgpa" for w in res["warnings"])
