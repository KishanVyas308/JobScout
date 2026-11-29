"""End-to-end through the CLI: the Phase 1 acceptance path, with synthetic data and no network."""
from __future__ import annotations

import json

from jobscout.cli import main


def run(home, *argv, capsys):
    code = main(["--home", str(home), "--json", *argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip().startswith(("{", "[")) else out)


def test_acceptance_path(tmp_path, capsys):
    h = tmp_path / "home"
    assert run(h, "demo", capsys=capsys)[0] == 0
    code, scan1 = run(h, "scan", "--offline", capsys=capsys)
    assert code == 0 and scan1["baseline"] and scan1["new"] == 16 and scan1["failed"] == 0

    code, t = run(h, "today", "--no-scan", capsys=capsys)
    assert t["count"] >= 5 and all(l["why"] for l in t["leads"])
    top = t["leads"][0]

    # shown leads do not repeat the same day
    assert run(h, "today", "--no-scan", capsys=capsys)[1]["count"] == 0

    # mark applied -> never again, and it is in the tracker
    assert run(h, "apply", top["id"], capsys=capsys)[0] == 0
    _, tr = run(h, "tracker", capsys=capsys)
    assert tr[0]["status"] == "applied"



def test_second_scan_reports_only_changes_via_cli(tmp_path, capsys):
    h = tmp_path / "home"
    run(h, "demo", capsys=capsys)
    run(h, "--now", "2026-11-29T09:00:00+00:00", "scan", "--offline", capsys=capsys)
    run(h, "demo", "--day", "2", capsys=capsys)
    _, s2 = run(h, "--now", "2026-12-20T09:00:00+00:00", "scan", "--offline", capsys=capsys)
    assert (s2["new"], s2["edited"], s2["closed"]) == (3, 1, 1) and not s2["baseline"]
    _, ids = run(h, "--now", "2026-12-20T09:00:00+00:00", "today", "--no-scan", "--peek", capsys=capsys)
    assert any(l["title"] == "Junior React Developer" for l in ids["leads"])


def test_applied_lead_never_returns_through_cli(tmp_path, capsys):
    h = tmp_path / "home"
    run(h, "demo", capsys=capsys)
    run(h, "--now", "2026-11-29T09:00:00+00:00", "scan", "--offline", capsys=capsys)
    _, t = run(h, "--now", "2026-11-29T09:00:00+00:00", "today", "--no-scan", "--peek", capsys=capsys)
    victim = t["leads"][0]["id"]
    run(h, "apply", victim, capsys=capsys)
    for now in ("2026-11-30", "2027-03-01", "2028-01-01"):
        _, t = run(h, "--now", f"{now}T09:00:00+00:00", "today", "--no-scan", "--peek", capsys=capsys)
        assert victim not in {l["id"] for l in t["leads"]}


def test_export_import_roundtrip(tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    run(a, "demo", capsys=capsys)
    run(a, "scan", "--offline", capsys=capsys)
    assert run(a, "export", str(tmp_path / "x.zip"), capsys=capsys)[0] == 0
    assert run(b, "import", str(tmp_path / "x.zip"), capsys=capsys)[0] == 0
    _, t = run(b, "today", "--no-scan", "--peek", capsys=capsys)
    assert t["count"] >= 5 and (b / "profile.yaml").exists()


def test_layer_commands_are_json_in_json_out(tmp_path, capsys, monkeypatch):
    import io
    h = tmp_path / "home"
    run(h, "demo", capsys=capsys)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"title": "QA Trainee", "location": "Ahmedabad",
                                                             "description": "0-1 yrs Selenium. 2026 batch", "company": {"name": "Z"}})))
    _, norm = run(h, "layer", "normalise", capsys=capsys)
    assert norm["cities"] == ["Ahmedabad"] and norm["role_family"] == "qa"
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"norm": norm})))
    _, flt = run(h, "layer", "filter", capsys=capsys)
    assert flt["passed"] is True
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"norm": norm})))
    _, sc = run(h, "layer", "score", capsys=capsys)
    assert sc["score"] > 40
