"""Weekly report from YOUR OWN data. It describes what your list produced, not the job market."""
from __future__ import annotations

import json
import sqlite3
import statistics
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from .config import iso
from .digest import to_html
from .layers import l9_action
from .scheduler.runner import needs_attention


def build(conn: sqlite3.Connection, cfg: dict, now: datetime, days: int = 7) -> dict:
    since = iso(now - timedelta(days=days))
    runs = conn.execute("SELECT * FROM runs WHERE status='done' AND finished>=? ORDER BY id", (since,)).fetchall()
    new_fps = [r[0] for r in conn.execute(
        "SELECT DISTINCT fingerprint FROM job_events WHERE event IN ('new','reposted') AND at>=? AND fingerprint IS NOT NULL", (since,))]
    passed, excl_codes, cities, fams, skills, stip, ctcs = 0, Counter(), Counter(), Counter(), Counter(), [], []
    for fp in new_fps:
        j = conn.execute("SELECT data FROM jobs WHERE fingerprint=?", (fp,)).fetchone()
        e = conn.execute("SELECT passed, exclusions FROM evaluations WHERE fingerprint=?", (fp,)).fetchone()
        if not j or not e:
            continue
        n = json.loads(j["data"])
        if e["passed"]:
            passed += 1
            cities.update(n["cities"] or ["(not stated)"])
            fams[n["role_family"]] += 1
            skills.update(n["skills"])
            if n["stipend"]:
                stip.append(n["stipend"]["monthly_max"])
            if n["ctc"]:
                ctcs.append(n["ctc"]["annual_max"])
        else:
            excl_codes.update({x["code"] for x in json.loads(e["exclusions"])})
    skip_reasons = Counter(r["reason"] for r in conn.execute("SELECT reason FROM actions WHERE kind='skip' AND at>=?", (since,)))
    tr = l9_action.tracker(conn, now)
    return {
        "week_ending": now.date().isoformat(), "days": days,
        "scans": len(runs), "companies_checked": sum(r["checked"] for r in runs),
        "new_roles_seen": len(new_fps), "new_passing_filters": passed, "new_filtered_out": len(new_fps) - passed,
        "top_filter_reasons": excl_codes.most_common(5),
        "closed_postings": conn.execute("SELECT COUNT(*) FROM job_events WHERE event='closed' AND at>=?", (since,)).fetchone()[0],
        "where_new_passing_roles_are": cities.most_common(6),
        "role_families": fams.most_common(6),
        "skills_most_listed": skills.most_common(10),
        "stated_stipend_monthly": {"n": len(stip), "median": int(statistics.median(stip)) if stip else None},
        "stated_ctc_annual": {"n": len(ctcs), "median": int(statistics.median(ctcs)) if ctcs else None},
        "you_skipped": dict(skip_reasons),
        "pipeline": dict(Counter(t["status"] for t in tr)),
        "followups_due": [f"{t['title']} — {t['company']}" for t in tr if t["followup_due"]],
        "needs_attention": [a for a in needs_attention(conn, now)],
        "companies_tracked": conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
    }


def markdown(d: dict) -> str:
    L = [f"# Weekly report — week ending {d['week_ending']}", "",
         f"> From your own list ({d['companies_tracked']} companies tracked). This describes what *your* sources produced, not the job market.", "",
         "## This week", f"- {d['scans']} scan(s), {d['companies_checked']} company checks",
         f"- {d['new_roles_seen']} new roles seen: {d['new_passing_filters']} passed your filters, {d['new_filtered_out']} did not",
         f"- {d['closed_postings']} postings closed"]
    if d["top_filter_reasons"]:
        L.append("- Most common reasons roles were filtered out: " + ", ".join(f"{c} ({n})" for c, n in d["top_filter_reasons"]))
    L += ["", "## What the new passing roles look like"]
    L.append("- Where: " + (", ".join(f"{c} {n}" for c, n in d["where_new_passing_roles_are"]) or "none"))
    L.append("- Role families: " + (", ".join(f"{c} {n}" for c, n in d["role_families"]) or "none"))
    L.append("- Skills listed most: " + (", ".join(f"{c} {n}" for c, n in d["skills_most_listed"]) or "none"))
    for k, label in (("stated_stipend_monthly", "Stipend per month"), ("stated_ctc_annual", "CTC per year")):
        v = d[k]
        L.append(f"- {label}: " + (f"median stated ₹{v['median']:,} (only {v['n']} role(s) stated it)" if v["n"] else "rarely stated"))
    L += ["", "## Your actions"]
    L.append("- Skipped: " + (", ".join(f"{r} {n}" for r, n in d["you_skipped"].items()) or "nothing"))
    L.append("- Pipeline: " + (", ".join(f"{s} {n}" for s, n in d["pipeline"].items()) or "empty"))
    if d["followups_due"]:
        L += ["", "## Follow-ups due"] + [f"- {x}" for x in d["followups_due"]]
    if d["needs_attention"]:
        L += ["", "## Needs attention"] + [f"- {a['company']}: {a['failures']} failure(s) — {a['last_error']}" for a in d["needs_attention"]]
    return "\n".join(L) + "\n"


def write(conn, cfg, now, out_dir: Path, days: int = 7) -> dict:
    d = build(conn, cfg, now, days)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = markdown(d)
    stem = f"weekly-{now.date().isoformat()}"
    (out_dir / f"{stem}.md").write_text(md)
    (out_dir / f"{stem}.html").write_text(to_html(md))
    return {"markdown": str(out_dir / f"{stem}.md"), "html": str(out_dir / f"{stem}.html"), "data": d}
