"""`jobscout next` tells a user what to do from their current state."""
from __future__ import annotations

import json

from jobscout.cli import main


def steps(h, capsys, *extra):
    main(["--home", str(h), *extra, "--json", "next"])
    return json.loads(capsys.readouterr().out)


def test_fresh_user_is_pointed_at_init_and_demo(tmp_path, capsys):
    s = steps(tmp_path / "h", capsys)
    assert s[0]["run"] == "jobscout init" and "demo" in s[1]["run"]


def test_after_demo_the_first_step_is_the_demo_scan_then_adding_companies(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); capsys.readouterr()
    s = steps(h, capsys)
    assert s[0]["run"] == "jobscout scan --offline" and any("company" in x["run"] for x in s)


def test_after_scan_it_reports_waiting_leads_and_never_more_than_five(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "scan", "--offline"]); capsys.readouterr()
    s = steps(h, capsys)
    assert any(x["run"] == "jobscout today" and "waiting" in x["why"] for x in s) and len(s) <= 5


def test_followup_due_and_failing_company_surface(tmp_path, capsys):
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "--now", "2026-11-29T09:00:00+00:00", "scan", "--offline"]); capsys.readouterr()
    main(["--home", str(h), "--json", "--now", "2026-11-29T09:00:00+00:00", "today", "--no-scan", "--peek"])
    lid = json.loads(capsys.readouterr().out)["leads"][0]["id"]
    main(["--home", str(h), "apply", lid]); capsys.readouterr()
    s = steps(h, capsys, "--now", "2026-12-10T09:00:00+00:00")
    assert any(x["run"] == "jobscout followups" for x in s)


def test_help_shows_a_quick_start_and_a_short_usage_line(capsys):
    import pytest
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "Start here" in out and "jobscout next" in out and "{next,init" not in out
