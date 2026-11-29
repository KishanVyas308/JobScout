"""jobscout command line. Every command can emit JSON (--json) so scripts and agents can drive it."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from urllib.parse import urljoin, urlparse

from werkzeug.serving import make_server

from . import __version__, profile_import, service, gaps as gaps_mod, packcheck, referrals, report as report_mod, demo as demo_mod, digest as digest_mod, discovery, emailimport, guards, paste as paste_mod
from .config import data_dir, home_dir, iso, load_config, parse_iso, utcnow
from .db import connect
from .layers import l0_profile, l3_normalise, l5_filters, l6_scoring, l9_action, l10_feedback
from .net import Fetcher
from .packs import CityDB, Taxonomy, read_company_csv
from .scheduler import runner
from .sources import ADAPTERS


class Ctx:
    def __init__(self, args):
        self.home = home_dir(args.home)
        self.cfg = load_config(self.home)
        self.now = parse_iso(args.now) if getattr(args, "now", None) else utcnow()
        self.json = getattr(args, "json", False)
        self.conn = connect(self.home / "jobscout.db")

    @property
    def profile_path(self) -> Path:
        return self.home / "profile.yaml"

    def profile(self) -> dict:
        return l0_profile.load_profile(self.profile_path)

    def fetcher(self, offline: bool) -> Fetcher:
        n = self.cfg["network"]
        return Fetcher(self.home / "cache", runner.allowed_hosts(self.conn, self.cfg), offline=offline,
                       min_interval=n["min_interval_s"], timeout=n["timeout_s"], retries=n["retries"],
                       cache_ttl_hours=n["cache_ttl_hours"])


def emit(ctx: Ctx, obj, text: str) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str) if ctx.json else text)


# ------------------------------------------------------------------ company helpers
def upsert_company(conn: sqlite3.Connection, row: dict, via: str) -> bool:
    exists = conn.execute("SELECT id FROM companies WHERE name=?", (row["name"],)).fetchone()
    vals = (row.get("website", ""), row.get("careers_url", ""), row.get("ats", ""), row.get("ats_token", ""),
            row.get("city", ""), row.get("type", "unknown") or "unknown", row.get("priority", "normal") or "normal")
    if exists:
        conn.execute("UPDATE companies SET website=?, careers_url=?, ats=?, ats_token=?, city=?, type=?, priority=? WHERE id=?",
                     (*vals, exists["id"]))
    else:
        conn.execute("INSERT INTO companies(name,website,careers_url,ats,ats_token,city,type,priority,added_via) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", (row["name"], *vals, via))
    conn.commit()
    return not exists


# ------------------------------------------------------------------ commands
def cmd_init(a, ctx: Ctx):
    if a.from_json:
        text = sys.stdin.read() if a.from_json == "-" else Path(a.from_json).read_text(encoding="utf-8-sig")
        res = profile_import.parse_profile(text)
        for e in res["errors"]:
            print(f"error  {e['path'] or 'profile'}: {e['message']}", file=sys.stderr)
        for w in res["warnings"]:
            print(f"note   {w['path'] or 'profile'}: {w['message']}", file=sys.stderr)
        if res["errors"]:
            print("Nothing was saved.", file=sys.stderr)
            return 2
        if not a.check:
            l0_profile.save_profile(ctx.profile_path, res["profile"])
        emit(ctx, {"valid": True, "saved": not a.check, "notes": len(res["warnings"])},
             f"Profile is valid ({len(res['warnings'])} note(s))." + ("" if a.check else f" Saved to {ctx.profile_path}."))
        return 0
    if a.demo:
        p = demo_mod.install_profile(ctx.home, force=True)
        emit(ctx, {"profile": str(p)}, f"Demo (synthetic) profile written to {p}")
        return 0
    if a.from_file:
        data = l0_profile.normalise_profile(__import__("yaml").safe_load(Path(a.from_file).read_text()))
    else:
        existing = ctx.profile() if ctx.profile_path.exists() else None
        data = l0_profile.run_wizard(input, print, existing)
    errs = l0_profile.validate(data)
    if errs:
        print("Profile problems:\n - " + "\n - ".join(errs), file=sys.stderr)
        return 2
    l0_profile.save_profile(ctx.profile_path, data)
    emit(ctx, {"profile": str(ctx.profile_path)}, f"Saved {ctx.profile_path} (private; edit it any time).")
    return 0


def _fmt_update(st: dict) -> str:
    L = [f"Installed: {st['current']}    Updates: {st['mode']}" + ("" if st["mode"] != "off" else " (never contacts GitHub on its own)")]
    if st["latest"]:
        L.append(f"Latest release: {st['latest']['tag']}" + ("   <- newer than yours" if st["newer"] else "   (you are up to date)"))
        if st["newer"] and st["latest"].get("notes"):
            L.append("What's new: " + " ".join(st["latest"]["notes"].split())[:300])
    if st["last_check"]:
        L.append(f"Last checked: {st['last_check'][:16].replace('T', ' ')} UTC")
    if st["error"]:
        L.append(f"Last check failed: {st['error']}")
    if st["install"] != "git":
        L.append("This copy was not installed from a git clone, so it cannot update itself (reinstall the new version instead).")
    return "\n".join(L)


def cmd_update(a, ctx: Ctx):
    from . import updater
    if a.mode:
        updater.set_mode(ctx.conn, a.mode)
        extra = {"off": "JobScout will never contact GitHub about updates.",
                 "notify": "JobScout will check at most once a day when it starts, and tell you. You decide.",
                 "auto": "JobScout will also update itself when it is safe: a clean clone of the official repo, a tagged release at least a day old, no dependency changes."}[a.mode]
        emit(ctx, {"mode": a.mode}, f"Updates: {a.mode}. {extra}")
        return 0
    if a.rollback:
        r = updater.rollback(ctx.conn)
        emit(ctx, r, r["message"])
        return 0 if r["ok"] else 2
    if a.status:
        st = updater.status(ctx.conn)
        emit(ctx, st, _fmt_update(st))
        return 0
    if a.auto:                                   # what a timer calls: obey the configured mode, stay quiet
        r = updater.auto_update(ctx.conn, ctx.home, ctx.now)
        emit(ctx, r, r["message"])
        return 0
    print("Checking GitHub for the latest release (this once, because you asked)...", file=sys.stderr)
    st = updater.check(ctx.conn, ctx.home, ctx.now, force=True)
    if st["error"] and not st["latest"]:
        emit(ctx, st, _fmt_update(st))
        return 2
    if a.check or not st["newer"]:
        emit(ctx, st, _fmt_update(st))
        return 0
    if not ctx.json:
        print(_fmt_update(st))
    if not a.yes:
        if not sys.stdin.isatty():
            emit(ctx, st, "") if ctx.json else None
            print("Run again with --yes to apply it.", file=sys.stderr)
            return 0
        if input(f"Update to {st['latest']['tag']} now? [y/N] ").strip().lower() not in ("y", "yes"):
            return 0
    r = updater.update_now(ctx.conn, ctx.now)
    if ctx.json:
        emit(ctx, {**st, "update": r}, "")
    else:
        print(r["message"], file=sys.stderr if not r["ok"] else sys.stdout)
    return 0 if r["ok"] else 2


def cmd_profile_prompt(a, ctx: Ctx):
    print(profile_import.build_prompt())
    return 0


def cmd_demo(a, ctx: Ctx):
    prof = demo_mod.install_profile(ctx.home, force=a.force or a.mode == "switcher", mode=a.mode)
    added = sum(upsert_company(ctx.conn, c, "demo") for c in demo_mod.demo_companies())
    primed = demo_mod.prime_cache(ctx.home / "cache", day=a.day)
    emit(ctx, {"profile": str(prof), "companies_added": added, "fixtures_primed": primed, "day": a.day},
         f"Demo ready (day {a.day}): {primed} synthetic fixtures cached, {added} new demo companies.\n"
         "Next: jobscout scan --offline && jobscout today")
    return 0


def cmd_scan(a, ctx: Ctx):
    s = runner.run_scan(ctx.conn, ctx.cfg, ctx.profile(), ctx.fetcher(a.offline), ctx.now, offline=a.offline,
                        budget=a.budget, only=a.company, resume=not a.no_resume)
    emit(ctx, {"run_id": s.run_id, "baseline": s.baseline, "checked": s.checked, "failed": s.failed,
               "skipped": s.skipped, "new": s.new, "edited": s.edited, "closed": s.closed, "reopened": s.reopened,
               "resumed": s.resumed, "failures": s.failures, "summary": s.text},
         "Run log: " + s.text + ("\n" + "\n".join(f"  ! {f['company']}: {f['error']}" + (" (paused)" if f["paused"] else "")
                                                   for f in s.failures) if s.failures else ""))
    return 0


def _maybe_catch_up(ctx: Ctx, offline: bool) -> None:
    """If the machine was off, catch up on the missed scan before listing leads."""
    last = ctx.conn.execute("SELECT finished FROM runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
    if last and (ctx.now - parse_iso(last["finished"])).total_seconds() < 20 * 3600:
        return
    if not ctx.conn.execute("SELECT 1 FROM companies WHERE ats!=''").fetchone():
        return
    has_real = ctx.conn.execute("SELECT 1 FROM companies WHERE ats!='' AND added_via!='demo'").fetchone() is not None
    off = offline or not has_real          # demo-only data never goes online
    runner.run_scan(ctx.conn, ctx.cfg, ctx.profile(), ctx.fetcher(off), ctx.now, offline=off)


def _fmt_lead(d: dict, i: int) -> str:
    where = ", ".join(d["cities"]) or "location not stated"
    L = [f"{i:>2}. [{d['score']:>3}] {d['title']} — {d['company']} ({where})   id {d['id']}"]
    if d["url"]:
        L.append(f"      {d['url']}")
    if d["reappeared"]:
        L.append("      (shown before; this is its one reminder)")
    if d["note"]:
        L.append(f"      NOTE: {d['note']}")
    L += [f"      · {w}" for w in d["why"][:4]]
    if d.get("referrals"):
        L.append(f"      you know {len(d['referrals'])} at this company: " + ", ".join(r["name"] for r in d["referrals"]) + f"   (jobscout referral {d['id']})")
    if d.get("via") in ("remotive", "remoteok"):
        L.append("      via " + {"remotive": "Remotive", "remoteok": "RemoteOK"}[d["via"]])
    if d["gaps"]:
        L.append("      gaps: " + ", ".join(d["gaps"]))
    if d["warnings"]:
        L.append("      heads-up: " + "; ".join(d["warnings"]))
    for t in d["trust"]:
        L.append(f"      ⚠ sign to check: {t['label']} — {t['evidence']}")
    return "\n".join(L)


def cmd_today(a, ctx: Ctx):
    if not a.no_scan:
        _maybe_catch_up(ctx, a.offline)
    items = l9_action.today(ctx.conn, ctx.cfg, ctx.now, limit=a.limit, mark=not a.peek)
    out = {"count": len(items), "leads": items}
    if a.show_excluded:
        out["excluded"] = l9_action.excluded(ctx.conn)
    text = (f"Today: {len(items)} lead(s)\n\n" + "\n\n".join(_fmt_lead(d, i) for i, d in enumerate(items, 1))
            if items else "Today: nothing new that matches. (`jobscout scan`, or `jobscout today --show-excluded` to see what was filtered and why)")
    if a.show_excluded:
        text += "\n\nFiltered out (with reasons):\n" + "\n".join(
            f"  - {e['title']} — {e['company']}: " + "; ".join(e["reasons"]) for e in out["excluded"])
    emit(ctx, out, text)
    return 0


def cmd_explain(a, ctx: Ctx):
    d = l9_action.explain_lead(ctx.conn, l9_action.resolve(ctx.conn, a.id))
    if a.rephrase:
        from .extras import ollama      # optional extra: loopback only, never changes the score
        try:
            d["rephrased"] = ollama.rephrase(d["title"], d.get("company", ""), d.get("why", []), a.model, a.ollama_url)
        except (ollama.LocalModelUnavailable, ValueError) as e:
            d["rephrased"] = None
            d["rephrase_error"] = str(e)
    text = [f"{d['title']} — {d.get('company', '')}  score {d.get('score')}  status {d['status']}",
            "passed hard filters" if d["passed_filters"] else "EXCLUDED: " + "; ".join(d["exclusions"])]
    text += ["  " + w for w in d.get("why", [])]
    if a.rephrase:
        text += ["", "  In plain words (local model, optional; the score above is unchanged): " + d["rephrased"]
                 if d.get("rephrased") else f"  (rephrase unavailable: {d.get('rephrase_error')})"]
    if d.get("readiness") is not None:
        text += [f"  readiness: you already have {d['readiness']}% of the listed skills"]
    text += [f"  sign to check: {t['label']} — {t['evidence']}" for t in d.get("trust", [])]
    text += [f"  history: {e['at'][:10]} {e['event']} {e['detail']}" for e in d["events"]]
    emit(ctx, d, "\n".join(text))
    return 0


def _action(a, ctx: Ctx, kind: str):
    fp = l9_action.resolve(ctx.conn, a.id)
    if kind == "skip":
        l9_action.skip(ctx.conn, fp, a.reason, ctx.now)
        r = {"fingerprint": fp, "skipped": a.reason}
    elif kind == "snooze":
        r = {"fingerprint": fp, "until": l9_action.snooze(ctx.conn, fp, a.days, ctx.now)}
    else:
        r = l9_action.set_status(ctx.conn, fp, kind, ctx.now, ctx.cfg, getattr(a, "notes", "") or "")
    emit(ctx, r, f"{kind}: done ({fp[:10]})" + (f"; follow-up on {r['followup_at'][:10]}" if r.get("followup_at") else ""))
    return 0


def cmd_status(a, ctx: Ctx):
    r = l9_action.set_status(ctx.conn, l9_action.resolve(ctx.conn, a.id), a.to, ctx.now, ctx.cfg, a.notes or "")
    emit(ctx, r, f"status set to {a.to}")
    return 0


def cmd_tracker(a, ctx: Ctx):
    rows = l9_action.tracker(ctx.conn, ctx.now)
    emit(ctx, rows, "\n".join(
        f"{r['status']:<13} {r['title']} — {r['company']}  id {r['id']}"
        + (f"  applied {r['applied_at'][:10]}" if r["applied_at"] else "")
        + ("  FOLLOW UP DUE" if r["followup_due"] else "")
        + ("  (posting closed)" if r["posting"] == "closed" else "") for r in rows) or "Tracker is empty.")
    return 0


def cmd_followups(a, ctx: Ctx):
    due = [t for t in l9_action.tracker(ctx.conn, ctx.now) if t["followup_due"]]
    emit(ctx, due, "\n".join(f"Follow up: {t['title']} — {t['company']} (applied {t['applied_at'][:10]}). "
                             "Draft: 'Hello, I applied for this role on that date and wanted to check on the status. "
                             "Happy to share anything else you need.'  (review it; JobScout never sends)" for t in due)
         or "No follow-ups due.")
    return 0


def cmd_attention(a, ctx: Ctx):
    rows = runner.needs_attention(ctx.conn, ctx.now)
    emit(ctx, rows, "\n".join(f"{r['company']}: {r['failures']} failure(s)"
                              + (f", paused until {r['paused_until'][:10]}" if r["paused"] else "") + f" — {r['last_error']}"
                              for r in rows) or "Nothing needs attention.")
    return 0


def cmd_digest(a, ctx: Ctx):
    prof = ctx.profile()
    if prof["mode"] == "switcher" and prof["switcher"].get("discreet") and not a.force:
        print("Discreet mode is on: no digest file is written. Use `jobscout today`, or --force to write one anyway.", file=sys.stderr)
        return 2
    items = l9_action.today(ctx.conn, ctx.cfg, ctx.now, mark=False)
    paths = digest_mod.write_digest(ctx.conn, ctx.cfg, ctx.now, items, Path(a.out) if a.out else ctx.home / "digests")
    emit(ctx, paths, f"Wrote {paths['markdown']} and {paths['html']}")
    return 0


def cmd_company(a, ctx: Ctx):
    if a.company_cmd == "add":
        if a.ats and a.ats not in ADAPTERS:
            print(f"unknown ats {a.ats!r}; choose from {', '.join(ADAPTERS)}", file=sys.stderr)
            return 2
        new = upsert_company(ctx.conn, {"name": a.name, "website": a.website or "", "careers_url": a.careers_url or "",
                                        "ats": a.ats or "", "ats_token": a.token or "", "city": a.city or "",
                                        "type": a.type or "unknown", "priority": a.priority}, "manual")
        emit(ctx, {"added": new, "name": a.name}, f"{'Added' if new else 'Updated'} {a.name}")
    elif a.company_cmd == "import":
        rows = read_company_csv(Path(a.csv))
        n = sum(upsert_company(ctx.conn, r, "csv") for r in rows)
        emit(ctx, {"rows": len(rows), "added": n}, f"Imported {len(rows)} rows ({n} new).")
    else:
        rows = [dict(r) for r in ctx.conn.execute("SELECT name,ats,ats_token,city,type,priority,fail_count,added_via FROM companies ORDER BY name")]
        emit(ctx, rows, "\n".join(f"{r['name']:<28} {r['ats'] or '-':<11} {r['city']:<14} {r['priority']}" for r in rows) or "No companies yet.")
    return 0


def cmd_doctor(a, ctx: Ctx):
    hosts = {n: list(ad.hosts) for n, ad in ADAPTERS.items()}
    user_hosts = sorted(runner.allowed_hosts(ctx.conn, ctx.cfg) - {h for v in hosts.values() for h in v})
    bad = guards.audit_sources()
    report = {
        "version": __version__, "home": str(ctx.home),
        "adapters": {n: {"hosts": hosts[n] or "(company careers_url, user-supplied)", "needs_credentials": False,
                         "robots_txt": "not consulted (documented public API)" if ADAPTERS[n].documented_api else "consulted"}
                     for n in ADAPTERS},
        "extra_allowed_hosts": user_hosts,
        "any_host_needs_credentials": bool(bad),
        "credential_audit_findings": bad,
        "profile_present": ctx.profile_path.exists(),
        "companies": ctx.conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
        "bundled_data": str(data_dir()),
        "telemetry": "none", "cdn": "none",
        "updates": {"mode": __import__("jobscout.updater", fromlist=["x"]).get_mode(ctx.conn),
                    "hosts_if_you_turn_it_on": ["api.github.com (version check)", "github.com via git (only when you apply an update)"],
                    "default": "off: JobScout never contacts GitHub about updates unless you turn this on or run `jobscout update`"},
    }
    lines = [f"JobScout {__version__}   home: {ctx.home}", "", "Hosts this tool may contact (everything else is blocked):"]
    for n, ad in ADAPTERS.items():
        lines.append(f"  {n:<11} {', '.join(ad.hosts) or '(only your own careers_url hosts)':<34} credentials: none   "
                     f"robots.txt: {report['adapters'][n]['robots_txt']}")
    lines += [f"  your careers hosts / extra: {', '.join(user_hosts) or '(none)'}", "",
              "Any host needs credentials: " + ("YES — see findings below" if bad else "no"),
              f"Profile: {'found' if report['profile_present'] else 'missing (run jobscout init or jobscout demo)'}",
              f"Companies tracked: {report['companies']}", "Telemetry: none.  CDN: none.  Accounts/API keys: not used."]
    lines += ["", f"Updates: {report['updates']['mode']}. " + report["updates"]["default"],
              "  if enabled/asked: api.github.com (version check), github.com via git (only when applying)"]
    lines += [f"  !! {b['file']}:{b['line']} {b['text']}" for b in bad]
    emit(ctx, report, "\n".join(lines))
    return 1 if bad else 0


def cmd_export(a, ctx: Ctx):
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "jobscout.db"
        dst = sqlite3.connect(snap)
        ctx.conn.backup(dst)
        dst.close()
        with zipfile.ZipFile(a.file, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "jobscout.db")
            for n in ("profile.yaml", "config.yaml"):
                if (ctx.home / n).exists():
                    z.write(ctx.home / n, n)
    Path(a.file).chmod(0o600)
    emit(ctx, {"file": a.file}, f"Exported database + profile to {a.file} (private: contains your profile).")
    return 0


def cmd_import(a, ctx: Ctx):
    has_data = any(ctx.conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in ("companies", "runs", "jobs"))
    if has_data and not a.force:
        print("Existing data found; re-run with --force to overwrite it.", file=sys.stderr)
        return 2
    ctx.conn.close()
    for sidecar in ("jobscout.db-wal", "jobscout.db-shm"):
        (ctx.home / sidecar).unlink(missing_ok=True)
    with zipfile.ZipFile(a.file) as z:
        for name in z.namelist():
            if name in ("jobscout.db", "profile.yaml", "config.yaml"):      # never extract anything else
                z.extract(name, ctx.home)
    emit(ctx, {"imported": a.file}, f"Imported {a.file} into {ctx.home}")
    return 0


def cmd_feedback(a, ctx: Ctx):
    prof = ctx.profile()
    if a.feedback_cmd == "reset":
        l10_feedback.reset(ctx.conn, iso(ctx.now))
        from .scheduler.runner import evaluate_all
        evaluate_all(ctx.conn, prof, CityDB.load(), ctx.cfg, ctx.now)
        ctx.conn.commit()
        emit(ctx, {"reset": True}, "Feedback forgotten: scores no longer include anything learned before now.")
        return 0
    fb = l10_feedback.learn(ctx.conn, prof)
    sug = l10_feedback.suggestions(fb, prof)
    out = {"enabled": ctx.cfg["feedback"]["enabled"], **l10_feedback.summary(fb), "suggestions": sug}
    lines = [f"Feedback is {'on' if out['enabled'] else 'OFF (config feedback.enabled)'}. Needs {l10_feedback.MIN_NEG}+ skips of one kind "
             f"({l10_feedback.MIN_POS}+ saves) before it moves a score; effect is capped at {l10_feedback.CAP_NEG}..+{l10_feedback.CAP_POS}.",
             f"Skips so far (since last reset): {out['skip_reasons'] or 'none'}"]
    for k, v in out["learned_against"].items():
        lines.append(f"  scoring down {k}: " + ", ".join(f"{x} ({n})" for x, n in v))
    for k, v in out["learned_toward"].items():
        lines.append(f"  scoring up {k}: " + ", ".join(f"{x} ({n})" for x, n in v))
    lines += ["", "Suggested filter edits (never applied automatically; edit profile.yaml yourself):"] + \
        [f"  - {s['message']}" for s in sug] if sug else ["", "No filter changes suggested."]
    emit(ctx, out, "\n".join(lines))
    return 0


def cmd_rescore(a, ctx: Ctx):
    from .scheduler.runner import evaluate_all
    n = evaluate_all(ctx.conn, ctx.profile(), CityDB.load(), ctx.cfg, ctx.now)
    ctx.conn.commit()
    emit(ctx, {"rescored": n}, f"Re-scored {n} open roles with your current profile and feedback.")
    return 0


def cmd_gaps(a, ctx: Ctx):
    r = gaps_mod.gap_report(ctx.conn, ctx.profile(), ctx.cfg, a.top)
    L = [f"Skill gaps across {r['leads_considered']} good-fit open roles (weighted by score):"]
    for g in r["gaps"]:
        L.append(f"\n{g['skill']} — in {g['leads']} role(s), e.g. " + "; ".join(g["examples"][:2]))
        p = g["plan"]
        if p:
            L += [f"  Two-week project: {p['title']}  ({p['note']})", f"    Week 1: {p['week1']}", f"    Week 2: {p['week2']}",
                  f"    Deliverable: {p['deliverable']}", f"    Say in interviews: {p['interview_line']}"]
        else:
            L.append("  (no project idea bundled for this skill yet; contributions welcome)")
    emit(ctx, r, "\n".join(L) if r["gaps"] else "No skill gaps found in your good-fit roles (or no roles yet).")
    return 0


def cmd_projects(a, ctx: Ctx):
    d = l9_action.explain_lead(ctx.conn, l9_action.resolve(ctx.conn, a.id))
    norm = json.loads(ctx.conn.execute("SELECT data FROM jobs WHERE fingerprint=?", (d["fingerprint"],)).fetchone()["data"])
    m = gaps_mod.project_map(norm, ctx.profile())
    emit(ctx, {**m, "readiness": d.get("readiness")},
         "\n".join([f"Readiness: {d.get('readiness')}% of listed skills" if d.get("readiness") is not None else "No skills listed in this posting."]
                    + [f"  {s}: shown in {', '.join(p)}" for s, p in m["covered_by_projects"].items()]
                    + [f"  {s}: not shown in any of your projects" for s in m["not_shown_in_any_project"]]))
    return 0


def cmd_resume_check(a, ctx: Ctx):
    text = Path(a.file).read_text(errors="replace")
    r = gaps_mod.resume_check(text, ctx.conn, ctx.profile(), ctx.cfg)
    k = [x for x in r if x.startswith(("you_list", "wanted"))]
    emit(ctx, r, "\n".join(f"{x.replace('_', ' ')}:\n  " + (", ".join(r[x]) or "(none)") for x in k) + "\n\n" + r["note"])
    return 0


def cmd_report(a, ctx: Ctx):
    prof = ctx.profile()
    if prof["mode"] == "switcher" and prof["switcher"].get("discreet") and not a.force:
        print("Discreet mode is on: no report file is written (use --force).", file=sys.stderr)
        return 2
    r = report_mod.write(ctx.conn, ctx.cfg, ctx.now, Path(a.out) if a.out else ctx.home / "digests", a.days)
    emit(ctx, r["data"] | {"files": {"markdown": r["markdown"], "html": r["html"]}},
         report_mod.markdown(r["data"]) + f"\nWrote {r['markdown']} and {r['html']}")
    return 0


def cmd_pack(a, ctx: Ctx):
    if a.paths:
        paths = [Path(p) for p in a.paths]
        paths = [f for p in paths for f in (p.rglob("*") if p.is_dir() else [p])]
    else:
        paths = list((data_dir() / "packs").rglob("*"))
    paths = [p for p in paths if p.suffix in (".yaml", ".csv")]
    errs = packcheck.check(paths)
    emit(ctx, {"files": len(paths), "errors": errs},
         (f"{len(paths)} file(s) checked: " + ("OK" if not errs else f"{len(errs)} problem(s)")) + "".join(f"\n  - {e}" for e in errs))
    return 1 if errs else 0


def next_steps(ctx: Ctx) -> list[dict]:
    """What to do now, from the user's current state. Most useful first; never more than five."""
    steps: list[dict] = []

    def add(why: str, cmd: str) -> None:
        steps.append({"why": why, "run": cmd})

    if not ctx.profile_path.exists():
        add("Tell JobScout about you (about 3 minutes, stays on this computer)", "jobscout init")
        add("Or look around first with made-up data (no network)", "jobscout demo && jobscout scan --offline && jobscout today")
        return steps
    prof = ctx.profile()
    real = ctx.conn.execute("SELECT COUNT(*) FROM companies WHERE ats!='' AND added_via!='demo'").fetchone()[0]
    demo = ctx.conn.execute("SELECT COUNT(*) FROM companies WHERE added_via='demo'").fetchone()[0]
    done = ctx.conn.execute("SELECT COUNT(*) FROM runs WHERE status='done'").fetchone()[0]
    last = ctx.conn.execute("SELECT finished FROM runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
    if not done and demo and not real:
        add("Run the demo scan (made-up data, no network)", "jobscout scan --offline")
    if real == 0 and demo:
        add("You are on demo data. Add a company you want to watch", 'jobscout company add "Name" --ats greenhouse --token <board> --city Ahmedabad')
        add("Or load companies from a CSV (name,website,careers_url,ats,ats_token,city,type,priority)", "jobscout company import my_companies.csv")
    elif real == 0:
        add("Add companies to watch (a careers page or a Greenhouse/Lever/Ashby board)", 'jobscout company add "Name" --careers-url https://... --ats careers --city Ahmedabad')
        add("Or discover IT offices in your city from OpenStreetMap, then find their careers pages", "jobscout discover overpass --city Ahmedabad && jobscout discover detect")
    if not done and real:
        add("Run your first scan (this one becomes the baseline)", "jobscout scan")
    elif last and (ctx.now - parse_iso(last["finished"])).total_seconds() > 20 * 3600 and real:
        add("It has been a while: catch up on new and changed roles", "jobscout scan")
    if done:
        n = len(l9_action.today(ctx.conn, ctx.cfg, ctx.now, mark=False))
        if n:
            add(f"{n} lead(s) are waiting, each with a written score", "jobscout today")
        else:
            add("Nothing new matches. See what your filters removed, and why", "jobscout today --show-excluded")
    due = [t for t in l9_action.tracker(ctx.conn, ctx.now) if t["followup_due"]]
    if due:
        add(f"{len(due)} follow-up(s) are due (drafts only; you send them)", "jobscout followups")
    bad = [a for a in runner.needs_attention(ctx.conn, ctx.now) if a["paused"]]
    if bad:
        add(f"{len(bad)} company page(s) keep failing and are paused", "jobscout attention")
    if done and not ctx.conn.execute("SELECT 1 FROM answers WHERE value!='' LIMIT 1").fetchone():
        add("Save answers you type into every form (notice period, links)", "jobscout answers set notice_period \"Immediate\"")
    if done and ctx.conn.execute("SELECT COUNT(*) FROM actions WHERE kind='skip'").fetchone()[0] >= 3:
        add("You have skipped a few roles; see what the scorer learned", "jobscout feedback show")
    if done and not ctx.conn.execute("SELECT 1 FROM connections LIMIT 1").fetchone() and prof["mode"] == "switcher":
        add("Find people you know at those companies (your own LinkedIn export)", "jobscout connections Connections.csv")
    if done:
        add("See the whole week at a glance", "jobscout report")
    return steps[:5]


def cmd_next(a, ctx: Ctx):
    steps = next_steps(ctx)
    emit(ctx, steps, "Next:\n" + "\n".join(f"  {i}. {s['why']}\n       {s['run']}" for i, s in enumerate(steps, 1)))
    return 0


def cmd_applied(a, ctx: Ctx):
    when = datetime.fromisoformat(a.date).replace(tzinfo=timezone.utc) if a.date else None
    r = service.record_past_application(ctx.conn, ctx.cfg, a.company, a.role, ctx.now, when)
    emit(ctx, r, f"Recorded: you applied to {r['role']} at {r['company']}. It will not be suggested again"
                 + (f"; follow-up on {r['followup_at'][:10]}." if r.get("followup_at") else "."))
    return 0


DEFAULT_PORT = 8765


def _maybe_update_at_start(ctx: Ctx) -> None:
    """Honour the user's update mode when the app starts. Off (the default) does nothing and contacts nobody."""
    from . import updater
    try:
        if updater.get_mode(ctx.conn) == "off":
            return
        r = updater.auto_update(ctx.conn, ctx.home, ctx.now)
        if r["action"] == "applied":
            print(r["message"] + " Restarting...")
            import os
            os.execv(sys.executable, [sys.executable, "-m", "jobscout.cli", *sys.argv[1:]])
        elif r["action"] in ("notified", "blocked", "waiting"):
            print(r["message"])
    except Exception as e:                        # an update problem must never stop the app from starting
        print(f"(update check skipped: {e})", file=sys.stderr)


def _probe_port(host: str, port: int) -> str:
    """'free' (nothing listening), 'jobscout' (a JobScout dashboard answers), or 'other' (some other program)."""
    import http.client
    import socket
    try:
        socket.create_connection((host, port), timeout=0.5).close()
    except OSError:
        return "free"
    try:
        conn = http.client.HTTPConnection(host, port, timeout=1.0)
        conn.request("GET", "/", headers={"Host": f"{host}:{port}"})
        marker = conn.getresponse().getheader("X-JobScout")
        conn.close()
        return "jobscout" if marker else "other"
    except (OSError, http.client.HTTPException):
        return "other"


def _open_browser(url: str) -> None:
    import webbrowser
    try:
        webbrowser.open(url)
    except Exception:                                 # no browser available (SSH session, container): the URL is printed above
        pass


def cmd_serve(a, ctx: Ctx):
    import ipaddress
    try:
        sys.stdout.reconfigure(line_buffering=True)      # show the URL immediately even when output is piped or logged
    except (AttributeError, ValueError):
        pass
    from . import auth
    from .dashboard.app import create_app
    loopback = a.host in ("127.0.0.1", "localhost", "::1")
    if not loopback:
        try:
            ip = ipaddress.ip_address(a.host)
        except ValueError:
            print("--host must be 127.0.0.1 or one private-network IP address (not a name, not 0.0.0.0).", file=sys.stderr)
            return 2
        if ip.is_unspecified or not ip.is_private:
            print("Refusing to bind a public or wildcard address. Use a private IP (10.x, 172.16-31.x, 192.168.x).", file=sys.stderr)
            return 2
        if not auth.enabled(ctx.home):
            print("Private-network mode needs a local password first: run `jobscout set-password`.", file=sys.stderr)
            return 2
        print("Note: this is plain HTTP; the password and your leads are readable on that network. "
              "Prefer an SSH tunnel (ssh -L 8765:127.0.0.1:8765 host) unless you trust the network.", file=sys.stderr)
    _maybe_update_at_start(ctx)
    app = create_app(ctx.home, allowed_hosts=tuple(a.allow_host or ()))
    shown = "127.0.0.1" if a.host == "localhost" else a.host
    explicit = a.port is not None
    start = a.port or DEFAULT_PORT
    server = None
    for port in ([start] if explicit else range(start, start + 20)):
        state = _probe_port(shown, port)
        if state == "jobscout":                      # a JobScout is already open there: use it, do not start a second
            url = f"http://{shown}:{port}"
            print(f"JobScout is already running at {url}. Opening it.")
            if not a.no_open:
                _open_browser(url)
            return 0
        if state == "free":
            try:
                server = make_server(a.host, port, app, threaded=True)
                break
            except OSError:
                pass                                   # lost a race for the port: treat as busy
        if explicit:
            print(f"Port {port} is in use by another program. Pick a different one, for example: jobscout --port {port + 1}", file=sys.stderr)
            return 2
    if server is None:
        print(f"No free port found between {start} and {start + 19}. Free one up, or choose one with --port.", file=sys.stderr)
        return 2
    if port != start:
        print(f"Port {start} is used by another program, so JobScout is using port {port} instead.")
    url = f"http://{shown}:{port}"
    print(f"JobScout is open at {url}   (press Ctrl+C here to stop it)")
    if not a.no_open:
        _open_browser(url)                             # only now: the port is bound, so the browser cannot land on someone else's app
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


def cmd_set_password(a, ctx: Ctx):
    import getpass
    from . import auth
    pw = sys.stdin.readline().rstrip("\n") if a.stdin else getpass.getpass("New dashboard password (min 8 chars): ")
    auth.set_password(ctx.home, pw)
    emit(ctx, {"ok": True}, "Password saved (salted hash, local). The dashboard now asks for it.")
    return 0


def cmd_connections(a, ctx: Ctx):
    r = referrals.import_linkedin_csv(ctx.conn, Path(a.file))
    emit(ctx, r, f"Imported {r['imported']} connections across {r['companies']} companies (local only).")
    return 0


def cmd_referral(a, ctx: Ctx):
    d = l9_action.explain_lead(ctx.conn, l9_action.resolve(ctx.conn, a.id))
    people = referrals.match(ctx.conn, d.get("company", ""), 10)
    out = {"lead": d["title"], "company": d.get("company"), "contacts": people,
           "drafts": [referrals.draft_ask(p, d["title"], d.get("company", "")) for p in people]}
    emit(ctx, out, (f"You know {len(people)} people at {d.get('company')}:\n" + "\n\n".join(
        f"- {p['name']} ({p['position']})\n  Draft (review, then send it yourself):\n  " + dr.replace("\n", "\n  ")
        for p, dr in zip(people, out["drafts"]))) if people else "No connections found at that company. (Import yours with `jobscout connections <csv>`.)")
    return 0


def cmd_feed(a, ctx: Ctx):
    from .sources import FEEDS
    notes = {"remotive": "Remotive asks for attribution and light use; leads are labelled 'via Remotive'.",
             "remoteok": "RemoteOK requires linking back and crediting it; leads are labelled 'via RemoteOK'."}
    if a.feed_cmd == "list":
        rows = {n: bool(ctx.conn.execute("SELECT 1 FROM companies WHERE ats=? AND added_via='feed'", (n,)).fetchone()) for n in FEEDS}
        emit(ctx, rows, "\n".join(f"{n}: {'on' if on else 'off'}" for n, on in rows.items()))
        return 0
    label = f"{FEEDS[a.name]} (feed)"
    if a.feed_cmd == "enable":
        upsert_company(ctx.conn, {"name": label, "ats": a.name, "priority": "normal"}, "feed")
        ctx.conn.execute("UPDATE companies SET added_via='feed' WHERE name=?", (label,))
        ctx.conn.commit()
        warn = "" if ctx.profile()["remote"].get("opt_in") else " Remote roles stay hidden until you opt in to remote in profile.yaml."
        emit(ctx, {"enabled": a.name}, f"Enabled {a.name}. {notes[a.name]}{warn} Check its terms yourself before heavy use.")
    else:
        ctx.conn.execute("UPDATE companies SET ats='' WHERE name=?", (label,))
        ctx.conn.commit()
        emit(ctx, {"disabled": a.name}, f"Disabled {a.name} (past leads are kept).")
    return 0


def _after_add(ctx: Ctx, r: dict) -> str:
    s = f"{r['event']}: {r['title']} — {r['company']}  id {r['id']}"
    if "score" in r:
        s += f"  score {r['score']}" + ("" if r["passed"] else "  (filtered out: " + "; ".join(r["exclusions"]) + ")")
    s += "".join(f"\n  sign to check: {t['label']} — {t['evidence']}" for t in r.get("trust", []))
    return s


def cmd_paste(a, ctx: Ctx):
    text = Path(a.file).read_text() if a.file else sys.stdin.read()
    if not text.strip():
        print("nothing to read (pipe text in, or use --file)", file=sys.stderr)
        return 2
    r = paste_mod.add_lead(ctx.conn, text, ctx.now, company_hint=a.company, profile=ctx.profile(), cfg=ctx.cfg)
    emit(ctx, r, _after_add(ctx, r))
    return 0


def cmd_import_email(a, ctx: Ctx):
    leads = emailimport.extract_leads(Path(a.file))
    prof = ctx.profile()
    res = [paste_mod.add_lead(ctx.conn, l["text"], ctx.now, company_hint=l["company_hint"], source="email") for l in leads]
    from .scheduler.runner import evaluate_all
    evaluate_all(ctx.conn, prof, CityDB.load(), ctx.cfg, ctx.now)
    ctx.conn.commit()
    emit(ctx, {"messages_leads": len(res), "new": sum(r["event"] == "new" for r in res), "leads": res},
         f"{len(res)} lead(s) found, {sum(r['event'] == 'new' for r in res)} new. Links were not opened; see `jobscout today`.")
    return 0


def cmd_answers(a, ctx: Ctx):
    if a.answers_cmd == "set":
        l9_action.answer_set(ctx.conn, a.key, a.value, ctx.now)
    data = l9_action.answers(ctx.conn)
    if a.answers_cmd == "get":
        data = {a.key: data.get(a.key, "")}
    emit(ctx, data, "\n".join(f"{k}: {v or '(blank)'}" for k, v in data.items()))
    return 0


def cmd_discover(a, ctx: Ctx):
    if a.discover_cmd == "overpass":
        url = discovery.overpass_url(a.city)
        f = Fetcher(ctx.home / "cache", {discovery.OVERPASS_HOST}, offline=a.offline, min_interval=ctx.cfg["network"]["min_interval_s"],
                    timeout=ctx.cfg["network"]["timeout_s"], retries=ctx.cfg["network"]["retries"], cache_ttl_hours=24 * 30)
        rows = discovery.parse_overpass(f.get(url, documented_api=True).text)
        n = discovery.add_discovered(ctx.conn, rows, a.city)
        emit(ctx, {"found": len(rows), "added": n}, f"OpenStreetMap: {len(rows)} IT offices in {a.city}, {n} new. "
             "Data (c) OpenStreetMap contributors, ODbL. Run `jobscout discover detect` to find their careers pages.")
        return 0
    rows = ctx.conn.execute("SELECT * FROM companies WHERE ats='' AND website!='' " + ("AND name=? " if a.company else "") +
                            "ORDER BY name LIMIT ?", ((a.company,) if a.company else ()) + (a.limit,)).fetchall()
    hosts = {(urlparse(r["website"]).hostname or "").lower() for r in rows}
    f = Fetcher(ctx.home / "cache", hosts | runner.allowed_hosts(ctx.conn, ctx.cfg), offline=a.offline,
                min_interval=ctx.cfg["network"]["min_interval_s"], timeout=ctx.cfg["network"]["timeout_s"],
                retries=ctx.cfg["network"]["retries"], cache_ttl_hours=24 * 7)
    found, errs = [], []

    allowed = hosts | runner.allowed_hosts(ctx.conn, ctx.cfg)     # read here: SQLite stays on the main thread

    def fetch_home(r):
        # One Fetcher per task: each company is a different host, so no site is hit faster than before.
        ft = Fetcher(ctx.home / "cache", allowed, offline=a.offline,
                     min_interval=ctx.cfg["network"]["min_interval_s"], timeout=ctx.cfg["network"]["timeout_s"],
                     retries=ctx.cfg["network"]["retries"], cache_ttl_hours=24 * 7)
        return ft.get(r["website"]).text

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, min(a.workers, 64))) as pool:
        futures = [(r, pool.submit(fetch_home, r)) for r in rows]
        for r, fut in futures:      # results are applied here, on the main thread (SQLite)
            try:
                html = fut.result()
            except Exception as e:      # robots, timeout, offline miss: skip this company, keep going
                errs.append({"company": r["name"], "error": str(e)[:160]})
                continue
            d = discovery.detect_ats(html, r["website"])
            if discovery.apply_detection(ctx.conn, r["id"], d):
                found.append({"company": r["name"], **d})
    # Second pass: no link on the homepage, so try the usual addresses on the company's own site.
    missing = [r for r in rows if not any(x["company"] == r["name"] for x in found)
               and not any(e["company"] == r["name"] for e in errs)]

    def probe(r):
        base = r["website"].rstrip("/")
        ft = Fetcher(ctx.home / "cache", allowed, offline=a.offline, min_interval=ctx.cfg["network"]["min_interval_s"],
                     timeout=ctx.cfg["network"]["timeout_s"], retries=0, cache_ttl_hours=24 * 7)
        for path in discovery.COMMON_PATHS:
            try:
                page = ft.get(urljoin(base + "/", path.lstrip("/")))
            except Exception:
                continue
            if page.status == 200 and discovery._CAREER_BODY.search(page.text[:200000]):
                return {"ats": "careers", "ats_token": "", "careers_url": urljoin(base + "/", path.lstrip("/"))}
        return {}

    with ThreadPoolExecutor(max_workers=max(1, min(a.workers, 64))) as pool:
        for r, fut in [(r, pool.submit(probe, r)) for r in missing]:
            d = fut.result()
            if discovery.apply_detection(ctx.conn, r["id"], d):
                found.append({"company": r["name"], **d})
    emit(ctx, {"checked": len(rows), "found": found, "errors": errs},
         f"Checked {len(rows)} homepage(s): {len(found)} careers page/ATS found, {len(errs)} skipped.\n"
         + "\n".join(f"  {x['company']}: {x['ats']} {x['ats_token'] or x['careers_url']}" for x in found))
    return 0


def cmd_layer(a, ctx: Ctx):
    """JSON in on stdin, JSON out: drive one pipeline layer in isolation."""
    req = json.load(sys.stdin)
    cities, tax = CityDB.load(), Taxonomy.load()
    if a.layer == "normalise":
        out = l3_normalise.normalise_job(req, req.get("company", {}), cities, tax)
    elif a.layer == "filter":
        ex, warn = l5_filters.apply_filters(req["norm"], ctx.profile(), cities, ctx.cfg)
        out = {"exclusions": ex, "warnings": warn, "passed": not ex}
    else:
        out = l6_scoring.score_job(req["norm"], ctx.profile(), cities, ctx.cfg, ctx.now)
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return 0


# ------------------------------------------------------------------ parser
EPILOG = """\
Start here
  jobscout                                                        open the app in your browser (easiest)
  jobscout demo && jobscout scan --offline && jobscout today     try it with made-up data (no network)
  jobscout init                                                   set up your own profile
  jobscout next                                                   not sure what to do? ask this

Every day
  jobscout scan      collect new and changed roles from your companies (polite, cached)
  jobscout today     the new roles worth your time, each with a written score
  jobscout apply <id> | skip <id> --reason wrong_stack | snooze <id>

Paste anything
  pbpaste | jobscout paste           WhatsApp / Telegram / placement-cell text becomes a scored lead
  jobscout import-email alert.eml    saved job-alert emails (links are never opened)

Learn more
  jobscout doctor    every host this tool may contact, and proof none needs a key
  jobscout gaps      the skills your good-fit roles ask for that you lack, with a two-week project each
  jobscout serve     the same thing in a browser, on localhost only
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="jobscout", description="Local-first job-lead finder for software freshers in India. No account, no API key, nothing leaves your computer.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EPILOG)
    p.add_argument("--home", help="data folder (default ~/.jobscout or $JOBSCOUT_HOME)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--now", help=argparse.SUPPRESS)
    p.add_argument("--version", action="version", version=f"jobscout {__version__}")
    sp = p.add_subparsers(dest="cmd", required=False, metavar="command")

    sp.add_parser("next", help="not sure what to do? this tells you, based on where you are").set_defaults(fn=cmd_next)

    s = sp.add_parser("init", help="onboarding wizard -> profile.yaml")
    s.add_argument("--demo", action="store_true", help="write the synthetic demo profile")
    s.add_argument("--from-file", help="load answers from a YAML file instead of asking")
    s.add_argument("--from-json", help="import a JSON profile (a file path, or - for stdin), e.g. one written by an AI chatbot")
    s.add_argument("--check", action="store_true", help="with --from-json: only validate, do not save")
    s.set_defaults(fn=cmd_init)

    s = sp.add_parser("update", help="check for a new release and update (updates are OFF by default; nothing contacts GitHub unless you ask)")
    s.add_argument("--mode", choices=("off", "notify", "auto"), help="off: never check (default). notify: check daily and tell me. auto: also update itself when it is safe")
    s.add_argument("--check", action="store_true", help="only check, do not update")
    s.add_argument("--status", action="store_true", help="show what is known, without contacting anyone")
    s.add_argument("--auto", action="store_true", help="for a timer: follow the configured mode quietly")
    s.add_argument("--rollback", action="store_true", help="go back to the version before the last update")
    s.add_argument("--yes", action="store_true", help="do not ask before updating")
    s.set_defaults(fn=cmd_update)
    sp.add_parser("profile-prompt", help="print the prompt that makes an AI chatbot write your profile JSON (pipe to pbcopy)").set_defaults(fn=cmd_profile_prompt)

    s = sp.add_parser("demo", help="load synthetic demo data (works offline)")
    s.add_argument("--day", type=int, choices=(1, 2), default=1, help="1 = first snapshot, 2 = the next day's changes")
    s.add_argument("--force", action="store_true", help="overwrite profile.yaml with the demo profile")
    s.add_argument("--mode", choices=("fresher", "switcher"), default="fresher", help="which synthetic profile to load")
    s.set_defaults(fn=cmd_demo)

    s = sp.add_parser("scan", help="collect jobs from your companies (incremental)")
    s.add_argument("--offline", action="store_true", help="use only cached and bundled data")
    s.add_argument("--budget", type=int)
    s.add_argument("--company")
    s.add_argument("--no-resume", action="store_true")
    s.set_defaults(fn=cmd_scan)

    s = sp.add_parser("today", help="new, good-match leads you have not acted on")
    s.add_argument("--offline", action="store_true")
    s.add_argument("--no-scan", action="store_true", help="do not catch up on missed scans")
    s.add_argument("--peek", action="store_true", help="do not mark leads as shown")
    s.add_argument("--limit", type=int)
    s.add_argument("--show-excluded", action="store_true")
    s.set_defaults(fn=cmd_today)

    s = sp.add_parser("explain", help="score breakdown, filters and history for one lead")
    s.add_argument("id")
    s.add_argument("--rephrase", action="store_true", help="OPTIONAL: plain-words version from a local Ollama model (never changes the score)")
    s.add_argument("--model", default="llama3.2")
    s.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    s.set_defaults(fn=cmd_explain)

    for k in ("apply", "save"):
        s = sp.add_parser(k, help=f"mark a lead {k}d" if k == "save" else "mark a lead applied (never shown again)")
        s.add_argument("id")
        s.add_argument("--notes")
        s.set_defaults(fn=lambda a, c, k=k: _action(a, c, "applied" if k == "apply" else "saved"))
    s = sp.add_parser("skip", help="hide a lead and record why")
    s.add_argument("id")
    s.add_argument("--reason", required=True, choices=l9_action.SKIP_REASONS)
    s.set_defaults(fn=lambda a, c: _action(a, c, "skip"))
    s = sp.add_parser("snooze", help="hide a lead for N days")
    s.add_argument("id")
    s.add_argument("--days", type=int, default=7)
    s.set_defaults(fn=lambda a, c: _action(a, c, "snooze"))
    s = sp.add_parser("status", help="move a lead along the pipeline")
    s.add_argument("id")
    s.add_argument("to", choices=l9_action.PIPELINE)
    s.add_argument("--notes")
    s.set_defaults(fn=cmd_status)

    sp.add_parser("tracker", help="your pipeline").set_defaults(fn=cmd_tracker)
    sp.add_parser("followups", help="follow-ups due (drafts only; nothing is sent)").set_defaults(fn=cmd_followups)
    sp.add_parser("attention", help="companies that keep failing").set_defaults(fn=cmd_attention)

    s = sp.add_parser("digest", help="write a Markdown + HTML digest file")
    s.add_argument("--out")
    s.add_argument("--force", action="store_true", help="write even in discreet mode")
    s.set_defaults(fn=cmd_digest)

    s = sp.add_parser("company", help="manage your company list")
    cs = s.add_subparsers(dest="company_cmd", required=True)
    c = cs.add_parser("add")
    c.add_argument("name")
    c.add_argument("--website")
    c.add_argument("--careers-url")
    c.add_argument("--ats", choices=[n for n in ADAPTERS if n not in ("remotive", "remoteok")])
    c.add_argument("--token", help="ATS board name, e.g. the Greenhouse board token")
    c.add_argument("--city")
    c.add_argument("--type", choices=["product", "startup", "gcc", "mnc", "service", "local_software_house"])
    c.add_argument("--priority", choices=["watch", "normal", "quiet"], default="normal")
    c = cs.add_parser("import")
    c.add_argument("csv")
    cs.add_parser("list")
    s.set_defaults(fn=cmd_company)

    sp.add_parser("doctor", help="list every host the tool may contact and whether any needs credentials").set_defaults(fn=cmd_doctor)
    s = sp.add_parser("export", help="one file with your database and profile")
    s.add_argument("file")
    s.set_defaults(fn=cmd_export)
    s = sp.add_parser("import", help="restore from an export file")
    s.add_argument("file")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_import)
    s = sp.add_parser("serve", help="local dashboard (localhost; or a private IP with a local password)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--allow-host", action="append", help="extra Host header to accept (private-network mode)")
    s.add_argument("--no-open", action="store_true", help="do not open the browser automatically")
    s.add_argument("--port", type=int, help=f"port to use (default {DEFAULT_PORT}; if that is busy JobScout picks the next free one)")
    s.set_defaults(fn=cmd_serve)
    s = sp.add_parser("feedback", help="what your skips and saves have taught the scorer; filter suggestions; reset")
    fb = s.add_subparsers(dest="feedback_cmd", required=True)
    fb.add_parser("show")
    fb.add_parser("reset")
    s.set_defaults(fn=cmd_feedback)
    sp.add_parser("rescore", help="re-run filters and scoring now (after editing profile.yaml or acting on leads)").set_defaults(fn=cmd_rescore)
    s = sp.add_parser("gaps", help="most common skill gaps in your good-fit roles, each with a two-week project")
    s.add_argument("--top", type=int, default=5)
    s.set_defaults(fn=cmd_gaps)
    s = sp.add_parser("projects", help="which of your projects supports which requirement of a lead")
    s.add_argument("id")
    s.set_defaults(fn=cmd_projects)
    s = sp.add_parser("resume-check", help="keywords your resume lacks vs your profile and your leads (never rewrites it)")
    s.add_argument("file", help="plain-text or markdown resume")
    s.set_defaults(fn=cmd_resume_check)
    s = sp.add_parser("report", help="weekly report from your own data (Markdown + HTML)")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--out")
    s.add_argument("--force", action="store_true", help="write even in discreet mode")
    s.set_defaults(fn=cmd_report)
    s = sp.add_parser("pack", help="contributors: validate city packs, company CSVs and the taxonomy")
    ps = s.add_subparsers(dest="pack_cmd", required=True)
    pc = ps.add_parser("check")
    pc.add_argument("paths", nargs="*", help="files or folders (default: the bundled packs)")
    s.set_defaults(fn=cmd_pack)
    s = sp.add_parser("set-password", help="set a local dashboard password (needed for private-network mode)")
    s.add_argument("--stdin", action="store_true", help="read the password from stdin (for scripts)")
    s.set_defaults(fn=cmd_set_password)
    s = sp.add_parser("connections", help="import your LinkedIn connections CSV (local file) for referral matching")
    s.add_argument("file")
    s.set_defaults(fn=cmd_connections)
    s = sp.add_parser("referral", help="people you know at a lead's company, with draft asks (nothing is sent)")
    s.add_argument("id")
    s.set_defaults(fn=cmd_referral)
    s = sp.add_parser("feed", help="opt in to a remote job feed (remotive, remoteok)")
    fs = s.add_subparsers(dest="feed_cmd", required=True)
    fs.add_parser("list")
    for k in ("enable", "disable"):
        fs.add_parser(k).add_argument("name", choices=["remotive", "remoteok"])
    s.set_defaults(fn=cmd_feed)
    s = sp.add_parser("applied", help="record a job you applied to earlier (before using JobScout)")
    s.add_argument("company")
    s.add_argument("--role", required=True)
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")
    s.set_defaults(fn=cmd_applied)
    s = sp.add_parser("paste", help="turn pasted job text (stdin or --file) into a lead")
    s.add_argument("--file")
    s.add_argument("--company", help="employer name if the text does not say")
    s.set_defaults(fn=cmd_paste)
    s = sp.add_parser("import-email", help="import a saved alert email (.eml) or .mbox; links are never followed")
    s.add_argument("file")
    s.set_defaults(fn=cmd_import_email)
    s = sp.add_parser("answers", help="your local answers bank (notice period, links, ...)")
    an = s.add_subparsers(dest="answers_cmd", required=True)
    an.add_parser("list")
    g = an.add_parser("get")
    g.add_argument("key")
    st = an.add_parser("set")
    st.add_argument("key")
    st.add_argument("value")
    s.set_defaults(fn=cmd_answers)
    s = sp.add_parser("discover", help="grow your company list (OpenStreetMap, careers/ATS detection)")
    s.add_argument("--offline", action="store_true")
    ds = s.add_subparsers(dest="discover_cmd", required=True)
    o = ds.add_parser("overpass", help="IT offices in a city from OpenStreetMap (cached; run rarely)")
    o.add_argument("--city", required=True)
    d = ds.add_parser("detect", help="find careers page / ATS from each company's own homepage")
    d.add_argument("--company")
    d.add_argument("--limit", type=int, default=25)
    d.add_argument("--workers", type=int, default=16, help="companies fetched at once (each is a different site)")
    s.set_defaults(fn=cmd_discover)
    s = sp.add_parser("layer", help="run one pipeline layer: JSON on stdin, JSON on stdout")
    s.add_argument("layer", choices=["normalise", "filter", "score"])
    s.set_defaults(fn=cmd_layer)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):          # plain `jobscout`: open the dashboard in the browser
        args = parser.parse_args([*(sys.argv[1:] if argv is None else argv), "serve"])
    try:
        ctx = Ctx(args)
        return args.fn(args, ctx) or 0
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
