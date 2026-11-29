"""Local dashboard: Flask + Jinja, own CSS, no JavaScript, no CDN, no external requests.

Safety: binds to localhost only (enforced by `jobscout serve`), rejects requests whose Host header is not
a loopback name (DNS-rebinding defence), requires a per-process CSRF token on every POST, and sends a
Content-Security-Policy that allows only same-origin resources. Nothing here contacts anyone or applies for you.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

import ipaddress
import time

from .. import auth, paste as paste_mod
from ..config import load_config, utcnow
from ..db import connect
from ..layers import l0_profile, l9_action
from ..scheduler import runner

LOOPBACK = {"127.0.0.1", "localhost", "[::1]", "::1"}


def create_app(home: Path, now_fn=None, allowed_hosts: tuple[str, ...] = ()) -> Flask:
    Path(home).mkdir(parents=True, exist_ok=True)
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    token = secrets.token_urlsafe(24)
    now_fn = now_fn or utcnow

    @app.template_filter("safe_url")
    def safe_url(u: str) -> str:
        return u if urlparse(u or "").scheme in ("http", "https") else ""

    fails = {"n": 0, "until": 0.0}

    def host_ok(host: str) -> bool:
        if host in LOOPBACK or host in allowed_hosts:
            return True
        try:        # a private-network IP is fine only when a local password is set
            return auth.enabled(home) and ipaddress.ip_address(host.strip("[]")).is_private
        except ValueError:
            return False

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
                from flask import Response
                return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="local dashboard"'})
            fails["n"] = 0
        if request.method == "POST" and not secrets.compare_digest(request.form.get("_token", ""), token):
            abort(400, "bad form token")
        g.conn = connect(Path(home) / "jobscout.db")
        g.cfg = load_config(Path(home))
        g.now = now_fn()

    @app.teardown_request
    def close(_):
        c = g.pop("conn", None)
        if c:
            c.close()

    @app.after_request
    def headers(r):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self'; style-src 'self'; frame-ancestors 'none'"
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        return r

    @app.context_processor
    def inject():
        discreet = False
        try:
            discreet = bool(profile()["mode"] == "switcher" and profile()["switcher"].get("discreet"))
        except FileNotFoundError:
            pass
        return {"token": token, "brand": "Notes" if discreet else "JobScout", "discreet": discreet}

    def profile():
        return l0_profile.load_profile(Path(home) / "profile.yaml")

    @app.errorhandler(FileNotFoundError)
    def no_profile(e):
        return render_template("message.html", title="No profile yet",
                               body="Run `jobscout init` (or `jobscout demo`) in a terminal first."), 200

    @app.get("/")
    def today():
        items = l9_action.today(g.conn, g.cfg, g.now, sticky_hours=24)
        profile()   # raises FileNotFoundError -> friendly page
        run = g.conn.execute("SELECT summary FROM runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
        return render_template("today.html", items=items, run=run["summary"] if run else None,
                               reasons=l9_action.SKIP_REASONS)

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
            elif kind == "skip":
                l9_action.skip(g.conn, fp, request.form.get("reason", "other"), g.now)
            elif kind == "snooze":
                l9_action.snooze(g.conn, fp, max(1, min(90, int(request.form.get("days", 7)))), g.now)
            else:
                abort(400, "unknown action")
            flash(f"{kind}: done")
        except ValueError as e:
            flash(str(e))
        return redirect(request.referrer if request.referrer and urlparse(request.referrer).hostname in ("127.0.0.1", "localhost") else url_for("today"))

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
            flash("Saved locally.")
            return redirect(url_for("answers"))
        return render_template("answers.html", data=l9_action.answers(g.conn))

    @app.route("/paste", methods=["GET", "POST"])
    def paste():
        result = None
        if request.method == "POST":
            text = request.form.get("text", "")[:20000]
            if text.strip():
                result = paste_mod.add_lead(g.conn, text, g.now, company_hint=request.form.get("company", "").strip() or None,
                                            profile=profile(), cfg=g.cfg)
        return render_template("paste.html", r=result)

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
        rows = g.conn.execute("SELECT name,ats,ats_token,city,type,priority,added_via,fail_count FROM companies ORDER BY name").fetchall()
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
