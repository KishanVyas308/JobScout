"""Local digest as Markdown and as a self-contained HTML file (no CDN, no external assets)."""
from __future__ import annotations

import html
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .layers import l9_action
from .scheduler.runner import needs_attention


def build_markdown(conn: sqlite3.Connection, cfg: dict, now: datetime, items: list[dict]) -> str:
    run = conn.execute("SELECT * FROM runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
    L = [f"# JobScout digest — {now.date().isoformat()}", ""]
    if run:
        L += [f"**Last scan:** {run['summary']}", ""]
    L += [f"## Today ({len(items)} leads)", ""]
    if not items:
        L += ["Nothing new that matches. Run `jobscout scan`, or add companies and paste leads.", ""]
    for i, d in enumerate(items, 1):
        where = ", ".join(d["cities"]) or "location not stated"
        L += [f"### {i}. {d['title']} — {d['company']}  ·  score {d['score']}/100",
              f"- Where: {where}  ·  type: {d['company_type']}  ·  id: `{d['id']}`"]
        if d["url"]:
            L.append(f"- Link: {d['url']}")
        if d["reappeared"]:
            L.append("- Shown before: this is its one reminder.")
        if d["note"]:
            L.append(f"- Note: {d['note']}")
        L.append("- Why this score:")
        L += [f"  - {w}" for w in d["why"]]
        if d["matched_skills"]:
            L.append("- Matched skills: " + ", ".join(d["matched_skills"]))
        if d.get("referrals"):
            L.append("- You know: " + ", ".join(f"{r['name']} ({r['position']})" for r in d["referrals"]))
        if d.get("via") in ("remotive", "remoteok"):
            L.append("- Source: via " + {"remotive": "Remotive", "remoteok": "RemoteOK"}[d["via"]])
        if d["gaps"]:
            L.append("- Gaps: " + ", ".join(d["gaps"]))
        if d["warnings"]:
            L.append("- Nearly excluded / heads-up: " + "; ".join(d["warnings"]))
        if d["trust"]:
            L.append("- Signs to check (not a verdict):")
            L += [f"  - {t['label']} — evidence: {t['evidence']}" for t in d["trust"]]
        L.append("")
    changes = conn.execute(
        "SELECT e.event, e.detail, j.title FROM job_events e JOIN jobs j USING(fingerprint) "
        "WHERE e.run_id=(SELECT MAX(id) FROM runs WHERE status='done') AND e.event IN ('edited','closed','reopened','reposted') "
        "LIMIT 40").fetchall()
    if changes:
        L += ["## Changes since the previous scan", ""]
        L += [f"- {c['event']}: {c['title']}" + (f" ({c['detail']})" if c["detail"] else "") for c in changes]
        L.append("")
    pages = conn.execute("SELECT detail FROM job_events WHERE event='page_changed' AND run_id=(SELECT MAX(id) FROM runs WHERE status='done')").fetchall()
    for p in pages:
        d = json.loads(p["detail"])
        L += [f"- Careers page changed at {d['company']}: " + " | ".join(d["added"][:3])]
    fu = [t for t in l9_action.tracker(conn, now) if t["followup_due"]]
    if fu:
        L += ["", "## Follow-ups due", ""] + [f"- {t['title']} at {t['company']} (applied {t['applied_at'][:10]})" for t in fu]
    att = needs_attention(conn, now)
    if att:
        L += ["", "## Needs attention", ""] + [
            f"- {a['company']}: {a['failures']} failure(s), {'paused until ' + a['paused_until'][:10] if a['paused'] else 'retrying'} — {a['last_error']}"
            for a in att]
    L += ["", "---", "JobScout finds leads; it never applies or messages anyone for you. Verify every posting yourself."]
    return "\n".join(L) + "\n"


def to_html(md: str) -> str:
    out, in_ul = [], False
    for line in md.split("\n"):
        e = html.escape(line)
        if line.startswith("### "):
            out.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.strip().startswith("- "):
            out.append(f"<div class='li' style='margin-left:{(len(line) - len(line.lstrip())) * 8}px'>• {html.escape(line.strip()[2:])}</div>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{e}</p>")
    return ("<!doctype html><meta charset='utf-8'><title>JobScout digest</title><style>"
            "body{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}"
            "h3{margin-bottom:.2rem}.li{margin:.1rem 0}hr{margin:2rem 0}</style>" + "\n".join(out))


def write_digest(conn, cfg, now, items, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = build_markdown(conn, cfg, now, items)
    stem = f"digest-{now.date().isoformat()}"
    (out_dir / f"{stem}.md").write_text(md)
    (out_dir / f"{stem}.html").write_text(to_html(md))
    return {"markdown": str(out_dir / f"{stem}.md"), "html": str(out_dir / f"{stem}.html")}
