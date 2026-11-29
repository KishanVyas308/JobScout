"""Local dashboard: Flask + Jinja, own CSS, no JavaScript, no CDN, no external requests.

Everything you can do in the terminal you can do here: first-run setup, add a company from a link, scan, act on leads,
record applications you made earlier. Safety: loopback only (or a private IP with a local password), Host-header check,
a CSRF token on every POST, a strict Content-Security-Policy. Nothing here applies for you or contacts anyone.
"""
from __future__ import annotations

import ipaddress
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import yaml
from flask import Flask, Response, abort, flash, g, redirect, render_template, request, url_for

from .. import auth, paste as paste_mod, profile_import, service, updater
from ..config import load_config, utcnow
from ..db import connect
from ..layers import l0_profile, l9_action
from ..packs import CityDB
from ..scheduler import runner

LOOPBACK = {"127.0.0.1", "localhost", "[::1]", "::1"}
OPEN_WITHOUT_PROFILE = {"setup", "demo", "static", "import_json", "profile_prompt"}


def create_app(home: Path, now_fn=None, allowed_hosts: tuple[str, ...] = (), update_fetcher=None) -> Flask:
    Path(home).mkdir(parents=True, exist_ok=True)
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    token = secrets.token_urlsafe(24)
    now_fn = now_fn or utcnow
    scans = service.ScanManager()
    app.extensions["scans"] = scans
    fails = {"n": 0, "until": 0.0}
    profile_path = Path(home) / "profile.yaml"

    def host_ok(host: str) -> bool:
        if host in LOOPBACK or host in allowed_hosts:
            return True
        try:        # a private-network IP is fine only when a local password is set
            return auth.enabled(home) and ipaddress.ip_address(host.strip("[]")).is_private
        except ValueError:
            return False

    @app.template_filter("safe_url")
    def safe_url(u: str) -> str:
        return u if urlparse(u or "").scheme in ("http", "https") else ""

    @app.template_filter("rupees")
    def rupees(n) -> str:
        return f"₹{int(n):,}"

    @app.before_request
    def guard():
        host = request.host.rsplit(":", 1)[0] if not request.host.startswith("[") else request.host.split("]")[0] + "]"
        if not host_ok(host):
            abort(400, "this dashboard only answers on localhost or your configured private address")
        if auth.enabled(home):
            if time.monotonic() < fails["until"]:
                abort(429, "too many failed logins; wait a minute")
            a = request.authorization
            if not (a and a.type == "basic" and auth.verify(home, a.password or "")):
                if a:
                    fails["n"] += 1
                    if fails["n"] >= 5:
                        fails["n"], fails["until"] = 0, time.monotonic() + 60
                return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="local dashboard"'})
            fails["n"] = 0
        if request.method == "POST" and not secrets.compare_digest(request.form.get("_token", ""), token):
            abort(400, "bad form token")
        g.conn = connect(Path(home) / "jobscout.db")
        g.cfg = load_config(Path(home))
        g.now = now_fn()
        if not profile_path.exists() and request.endpoint not in OPEN_WITHOUT_PROFILE:
            return redirect(url_for("setup"))

    @app.teardown_request
    def close(_):
        c = g.pop("conn", None)
        if c:
            c.close()

    @app.after_request
    def headers(r):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self'; frame-ancestors 'none'; form-action 'self'"
        r.headers["X-JobScout"] = "1"                 # lets a second `jobscout` find this one instead of fighting for the port
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        return r

    def profile() -> dict:
        return l0_profile.load_profile(profile_path)

    @app.context_processor
    def inject():
        discreet = False
        if profile_path.exists():
            try:
                p = profile()
                discreet = bool(p["mode"] == "switcher" and p["switcher"].get("discreet"))
            except Exception:
                pass
        banner = None
        try:
            st = updater.status(g.conn)
            if st["mode"] != "off" and st["newer"]:
                banner = {"latest": st["latest"]["tag"], "current": st["current"], "url": st["latest"].get("url", "")}
        except Exception:
            pass
        return {"update_banner": banner, "token": token, "brand": "Notes" if discreet else "JobScout", "discreet": discreet,
                "scanning": scans.state["running"], "skip_labels": service.SKIP_LABELS, "has_profile": profile_path.exists()}

    def back():
        ref = request.referrer
        if ref and urlparse(ref).hostname in ("127.0.0.1", "localhost", "::1") or (ref and auth.enabled(home)):
            return redirect(ref)
        return redirect(url_for("today"))

    # ------------------------------------------------------------------ Today
    @app.get("/")
    def today():
        items = l9_action.today(g.conn, g.cfg, g.now, sticky_hours=24)
        run = g.conn.execute("SELECT summary, finished, checked, failed, skipped, new_count FROM runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
        n_companies = g.conn.execute("SELECT COUNT(*) FROM companies WHERE ats!=''").fetchone()[0]
        removed = g.conn.execute("SELECT COUNT(*) FROM evaluations e JOIN jobs j USING(fingerprint) WHERE j.status='open' AND e.passed=0").fetchone()[0]
        return render_template("today.html", items=items, run=run, n_companies=n_companies, removed=removed)

    @app.get("/lead/<lid>")
    def lead(lid):
        try:
            d = l9_action.explain_lead(g.conn, l9_action.resolve(g.conn, lid))
        except ValueError:
            abort(404)
        return render_template("lead.html", d=d)

    @app.post("/act/<lid>")
    def act(lid):
        try:
            fp = l9_action.resolve(g.conn, lid)
            kind = request.form.get("action", "")
            if kind in ("applied", "saved"):
                l9_action.set_status(g.conn, fp, kind, g.now, g.cfg)
                flash("Marked as applied. It won't be suggested again." if kind == "applied" else "Saved to your list.")
            elif kind == "skip":
                l9_action.skip(g.conn, fp, request.form.get("reason", "other"), g.now)
                flash("Hidden. It will remember why.")
            elif kind == "snooze":
                l9_action.snooze(g.conn, fp, max(1, min(90, int(request.form.get("days", 7)))), g.now)
                flash("Snoozed. It will come back.")
            else:
                abort(400, "unknown action")
        except ValueError as e:
            flash(str(e))
        return back()

    # ------------------------------------------------------------------ Applied
    @app.get("/tracker")
    def tracker():
        return render_template("tracker.html", rows=l9_action.tracker(g.conn, g.now), pipeline=l9_action.PIPELINE)

    @app.post("/status/<lid>")
    def status(lid):
        try:
            l9_action.set_status(g.conn, l9_action.resolve(g.conn, lid), request.form.get("to", ""), g.now, g.cfg)
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("tracker"))

    # ------------------------------------------------------------------ Add (one place for everything you can add)
    @app.get("/add")
    def add():
        return render_template("add.html", today=g.now.date().isoformat())

    @app.post("/add/company")
    def add_company():
        from ..cli import upsert_company
        try:
            row = service.company_from_link(request.form.get("url", ""), request.form.get("name", ""), request.form.get("city", ""))
            kind = row.pop("_kind")
            upsert_company(g.conn, row, "manual")
            flash(f"Added {row['name']} ({kind}). Press Scan now to check it.")
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("add"))

    @app.post("/add/past")
    def add_past():
        try:
            raw = request.form.get("date", "").strip()
            when = datetime.fromisoformat(raw).replace(tzinfo=timezone.utc) if raw else None
            r = service.record_past_application(g.conn, g.cfg, request.form.get("company", ""), request.form.get("role", ""), g.now, when)
            flash(f"Recorded: {r['role']} at {r['company']}. It won't be suggested again.")
            return redirect(url_for("tracker"))
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("add"))

    @app.route("/paste", methods=["GET", "POST"])
    def paste():
        result = None
        if request.method == "POST":
            text = request.form.get("text", "")[:20000]
            if text.strip():
                result = paste_mod.add_lead(g.conn, text, g.now, company_hint=request.form.get("company", "").strip() or None,
                                            profile=profile(), cfg=g.cfg)
        return render_template("paste.html", r=result)

    # ------------------------------------------------------------------ Scan now
    @app.post("/scan")
    def scan():
        if not scans.start(home, now_fn):
            flash("A scan is already running.")
        return redirect(url_for("scanning"))

    @app.get("/scanning")
    def scanning():
        st = scans.state
        return render_template("scanning.html", st=st)

    # ------------------------------------------------------------------ Setup / Settings
    def form_context(p: dict) -> dict:
        cities = sorted(CityDB.load().cities)
        return {"prompt": profile_import.build_prompt(), "json_text": "", "json_errors": [], "json_warnings": [],
                "p": p, "cities": cities, "families": l0_profile.ROLE_FAMILIES, "types": l0_profile.COMPANY_TYPES,
                "breakers": l0_profile.DEAL_BREAKERS, "degrees": l0_profile.DEGREES,
                "skills_text": ", ".join(f"{s['name']}:{s['level']}" for s in p["skills"]),
                "depth_text": ", ".join(f"{k}:{v}" for k, v in p["switcher"]["skills_depth"].items())}

    @app.route("/setup", methods=["GET", "POST"])
    @app.route("/settings", methods=["GET", "POST"], endpoint="settings")
    def setup():
        existing = profile() if profile_path.exists() else l0_profile.normalise_profile({})
        editing = profile_path.exists()
        if request.method == "POST":
            try:
                p = service.profile_from_form(request.form, existing)
                l0_profile.save_profile(profile_path, p)
                runner.evaluate_all(g.conn, p, CityDB.load(), g.cfg, g.now)
                g.conn.commit()
                flash("Saved. Scores are updated." if editing else "You're set up. Add a company, then press Scan now.")
                return redirect(url_for("today" if editing else "add"))
            except ValueError as e:
                flash(str(e))
                existing = l0_profile.normalise_profile({**existing, "mode": request.form.get("mode", "fresher")})
        return render_template("setup.html", editing=editing, **form_context(existing))

    @app.get("/profile-prompt.txt")
    def profile_prompt():
        return Response(profile_import.build_prompt(), mimetype="text/plain",
                        headers={"Content-Disposition": 'attachment; filename="jobscout-profile-prompt.txt"'})

    @app.post("/setup/json")
    def import_json():
        """Smart setup: a JSON profile written by an AI (or by hand), pasted or uploaded. Nothing is saved unless it is valid."""
        text = request.form.get("json_text", "")
        up = request.files.get("file")
        if up and up.filename:
            text = up.read(profile_import.MAX_CHARS + 1).decode("utf-8-sig", errors="replace")
        editing = profile_path.exists()
        res = profile_import.parse_profile(text)
        if res["errors"]:
            existing = profile() if editing else l0_profile.normalise_profile({})
            ctx = form_context(existing)
            ctx.update(json_text=text[:profile_import.MAX_CHARS], json_errors=res["errors"], json_warnings=res["warnings"])
            return render_template("setup.html", editing=editing, **ctx)
        l0_profile.save_profile(profile_path, res["profile"])
        runner.evaluate_all(g.conn, res["profile"], CityDB.load(), g.cfg, g.now)
        g.conn.commit()
        flash("Profile imported" + (" and scores updated." if editing else ". Next, add a company or press Scan now."))
        for w in res["warnings"][:5]:
            flash(f"Note ({w['path'] or 'profile'}): {w['message']}")
        return redirect(url_for("today" if editing else "add"))

    @app.post("/demo")
    def demo():
        r = service.load_demo(home, "switcher" if request.form.get("mode") == "switcher" else "fresher")
        flash("Demo data loaded: made-up companies and a made-up profile. Nothing was fetched from the internet.")
        return redirect(url_for("today"))

    # ------------------------------------------------------------------ the rest
    # ------------------------------------------------------------------ Updates (opt-in)
    @app.get("/updates")
    def updates():
        st = updater.status(g.conn)
        return render_template("updates.html", st=st, can_rollback=bool(updater.get_meta(g.conn, "update_previous")))

    @app.post("/updates/mode")
    def updates_mode():
        mode = request.form.get("mode", "off")
        if mode not in updater.MODES:
            abort(400, "unknown mode")
        if mode == "auto" and not request.form.get("confirm_auto"):
            flash("To turn on automatic updates, tick the box that says you understand what it does.")
            return redirect(url_for("updates"))
        updater.set_mode(g.conn, mode)
        flash({"off": "Updates are off. Nothing will contact GitHub on its own.",
               "notify": "Update notices are on. Checked at most once a day when the app starts.",
               "auto": "Automatic updates are on, with the safety rules listed on this page."}[mode])
        return redirect(url_for("updates"))

    @app.post("/updates/check")
    def updates_check():
        st = updater.check(g.conn, home, g.now, force=True, fetcher=update_fetcher)
        flash(st["error"] or (f"{st['latest']['tag']} is available." if st["newer"] else "You are up to date."))
        return redirect(url_for("updates"))

    @app.post("/updates/apply")
    def updates_apply():
        r = updater.update_now(g.conn, g.now)
        flash(r["message"])
        return redirect(url_for("updates"))

    @app.post("/updates/rollback")
    def updates_rollback():
        flash(updater.rollback(g.conn)["message"])
        return redirect(url_for("updates"))

    @app.get("/more")
    def more():
        return render_template("more.html")

    @app.get("/excluded")
    def excluded():
        return render_template("excluded.html", rows=l9_action.excluded(g.conn, 200))

    @app.route("/answers", methods=["GET", "POST"])
    def answers():
        if request.method == "POST":
            for k, v in request.form.items():
                if not k.startswith("_") and k:
                    l9_action.answer_set(g.conn, k, v.strip(), g.now)
            new = request.form.get("_newkey", "").strip()
            if new and request.form.get("_newval", "").strip():
                l9_action.answer_set(g.conn, new, request.form["_newval"].strip(), g.now)
            flash("Saved on this computer.")
            return redirect(url_for("answers"))
        return render_template("answers.html", data=l9_action.answers(g.conn))

    @app.route("/companies", methods=["GET", "POST"])
    def companies():
        if request.method == "POST":
            from ..cli import upsert_company
            from ..sources import ADAPTERS
            f = request.form
            ats = f.get("ats", "")
            if f.get("name", "").strip() and ats in ("", *ADAPTERS):
                upsert_company(g.conn, {k: f.get(k, "").strip() for k in
                                        ("name", "website", "careers_url", "ats", "ats_token", "city", "type", "priority")}, "manual")
                flash("Company saved.")
            return redirect(url_for("companies"))
        rows = g.conn.execute("SELECT name,ats,ats_token,careers_url,city,type,priority,added_via,fail_count FROM companies ORDER BY name").fetchall()
        return render_template("companies.html", rows=rows, adapters=list(runner.ADAPTERS))

    @app.get("/gaps")
    def gaps():
        from .. import gaps as gaps_mod
        return render_template("gaps.html", r=gaps_mod.gap_report(g.conn, profile(), g.cfg, 8))

    @app.get("/feedback")
    def feedback():
        from ..layers import l10_feedback
        prof = profile()
        fb = l10_feedback.learn(g.conn, prof)
        return render_template("feedback.html", s=l10_feedback.summary(fb), sug=l10_feedback.suggestions(fb, prof),
                               enabled=g.cfg["feedback"]["enabled"])

    @app.get("/attention")
    def attention():
        return render_template("attention.html", rows=runner.needs_attention(g.conn, g.now))

    return app
