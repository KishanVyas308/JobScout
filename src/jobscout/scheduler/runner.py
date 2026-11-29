"""Daily, incremental scan: budget, priority queue, per-company timeout, circuit breaker, checkpoints."""
from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..config import iso, parse_iso
from ..layers import l3_normalise, l4_identity, l5_filters, l6_scoring, l7_trust, l10_feedback
from ..net import OfflineMiss
from ..packs import CityDB, Taxonomy
from ..sources import ADAPTERS

PRIORITY_RANK = {"watch": 0, "normal": 1, "quiet": 2}


@dataclass
class RunSummary:
    run_id: int
    baseline: bool
    checked: int = 0
    failed: int = 0
    skipped: int = 0
    new: int = 0
    edited: int = 0
    closed: int = 0
    reopened: int = 0
    resumed: bool = False
    failures: list[dict] = field(default_factory=list)
    text: str = ""


def allowed_hosts(conn: sqlite3.Connection, cfg: dict) -> set[str]:
    from urllib.parse import urlparse
    hosts = {h for a in ADAPTERS.values() for h in a.hosts}
    hosts |= {h.lower() for h in cfg["network"].get("extra_hosts", [])}
    for r in conn.execute("SELECT careers_url FROM companies WHERE careers_url!=''"):
        h = (urlparse(r["careers_url"]).hostname or "").lower()
        if h:
            hosts.add(h)
    return hosts


def due_companies(conn: sqlite3.Connection, now: datetime, budget: int, only: str | None = None,
                  offline: bool = False) -> list[sqlite3.Row]:
    rows = conn.execute("SELECT * FROM companies WHERE ats!=''").fetchall()
    out = []
    for r in rows:
        if r["added_via"] == "demo" and not offline:
            continue          # synthetic demo companies never trigger real requests
        if only and r["name"].lower() != only.lower():
            continue
        if r["paused_until"] and parse_iso(r["paused_until"]) > now:
            continue
        if not only and r["next_due"] and parse_iso(r["next_due"]) > now:
            continue
        out.append(r)
    out.sort(key=lambda r: (PRIORITY_RANK.get(r["priority"], 1), r["next_due"] or "", r["name"].lower()))
    return out[:budget]


def _call_with_timeout(fn, timeout: float):
    ex = ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(fn)
    try:
        return fut.result(timeout=timeout)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


def ingest_company(conn, company: dict, collected, adapter_name: str, run_id: int, now: str,
                   cities: CityDB, tax: Taxonomy) -> dict[str, int]:
    counts = {"new": 0, "edited": 0, "reopened": 0, "reposted": 0, "duplicate": 0, "unchanged": 0, "closed": 0}
    seen: set[str] = set()
    for raw in collected.jobs:
        norm = l3_normalise.normalise_job(
            {"title": raw.title, "location": raw.location, "description": raw.description, "url": raw.url,
             "posted_at": raw.posted_at}, company, cities, tax)
        norm["kind"] = raw.kind
        if raw.company_name:
            norm["company"] = raw.company_name
            norm["employer_key"] = raw.company_name.strip().lower()
        norm["via"] = adapter_name
        fp, ev = l4_identity.upsert_job(conn, company["id"], adapter_name, raw.ext_id, norm, run_id, now)
        seen.add(fp)
        counts[ev] += 1
    counts["closed"] = l4_identity.close_unseen(conn, company["id"], adapter_name, seen, run_id, now)
    if collected.snapshot is not None:
        conn.execute("INSERT INTO page_snapshots(company_id,text,at) VALUES(?,?,?) "
                     "ON CONFLICT(company_id) DO UPDATE SET text=excluded.text, at=excluded.at",
                     (company["id"], collected.snapshot, now))
        if collected.page_changes:
            conn.execute("INSERT INTO job_events(fingerprint,run_id,event,detail,at) VALUES(NULL,?,?,?,?)",
                         (run_id, "page_changed", json.dumps({"company": company["name"], "added": collected.page_changes[:20]}), now))
    return counts


def evaluate_all(conn: sqlite3.Connection, profile: dict, cities: CityDB, cfg: dict, now: datetime) -> int:
    """Re-run filters, scoring and trust for every open job (cheap, and picks up profile edits)."""
    n = 0
    fb = l10_feedback.learn(conn, profile) if cfg.get("feedback", {}).get("enabled", True) else None
    for r in conn.execute("SELECT * FROM jobs WHERE status='open'").fetchall():
        norm = json.loads(r["data"])
        excl, warn = l5_filters.apply_filters(norm, profile, cities, cfg)
        br = l6_scoring.score_job(norm, profile, cities, cfg, now, r["first_seen"])
        br["adjustments"] = l10_feedback.adjust(norm, fb)
        br["score"] = max(0, min(100, br["score"] + sum(a["points"] for a in br["adjustments"])))
        trust = l7_trust.trust_signs(norm, r["first_seen"], now, l4_identity.repost_count(conn, r["fingerprint"]))
        conn.execute(
            "INSERT INTO evaluations(fingerprint,score,passed,exclusions,warnings,breakdown,trust,evaluated_at) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(fingerprint) DO UPDATE SET score=excluded.score, passed=excluded.passed, "
            "exclusions=excluded.exclusions, warnings=excluded.warnings, breakdown=excluded.breakdown, "
            "trust=excluded.trust, evaluated_at=excluded.evaluated_at",
            (r["fingerprint"], br["score"], 0 if excl else 1, json.dumps(excl), json.dumps(warn),
             json.dumps(br), json.dumps(trust), iso(now)))
        n += 1
    return n


def _find_resumable(conn) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM runs WHERE status IN ('running','interrupted') ORDER BY id DESC LIMIT 1").fetchone()


def run_scan(conn: sqlite3.Connection, cfg: dict, profile: dict, fetcher, now: datetime, *,
             offline: bool = False, budget: int | None = None, only: str | None = None,
             resume: bool = True, adapters: dict | None = None) -> RunSummary:
    adapters = adapters or ADAPTERS
    sch = cfg["scheduler"]
    budget = budget or sch["daily_budget"]
    cities, tax = CityDB.load(), Taxonomy.load()
    nows = iso(now)

    prev = _find_resumable(conn) if resume else None
    if prev:
        run_id, resumed = prev["id"], True
        conn.execute("UPDATE runs SET status='running' WHERE id=?", (run_id,))
        baseline = bool(prev["baseline"])
    else:
        baseline = conn.execute("SELECT COUNT(*) FROM runs WHERE status='done'").fetchone()[0] == 0
        run_id = conn.execute("INSERT INTO runs(started,status,baseline,offline) VALUES(?,?,?,?)",
                              (nows, "running", int(baseline), int(offline))).lastrowid
        resumed = False
    conn.commit()
    s = RunSummary(run_id=run_id, baseline=baseline, resumed=resumed)
    done_ids = {r["company_id"] for r in conn.execute("SELECT company_id FROM run_items WHERE run_id=?", (run_id,))}

    try:
        for row in due_companies(conn, now, budget, only, offline):
            if row["id"] in done_ids:
                continue
            company = dict(row)
            adapter = adapters.get(company["ats"])
            status, detail = "ok", ""
            if adapter is None:
                status, detail = "failed", f"unknown ats {company['ats']!r}"
            else:
                prev_snap = conn.execute("SELECT text FROM page_snapshots WHERE company_id=?", (company["id"],)).fetchone()
                try:
                    collected = _call_with_timeout(
                        lambda: adapter.collect(fetcher, company, prev_snap["text"] if prev_snap else None),
                        sch["per_company_timeout_s"])
                    c = ingest_company(conn, company, collected, adapter.name, run_id, nows, cities, tax)
                    s.new += c["new"] + c["reposted"]
                    s.edited += c["edited"]
                    s.closed += c["closed"]
                    s.reopened += c["reopened"]
                    detail = json.dumps(c)
                except FutureTimeout:
                    status, detail = "failed", f"timed out after {sch['per_company_timeout_s']}s"
                except OfflineMiss as e:
                    status, detail = "skipped", str(e)
                except (KeyboardInterrupt, SystemExit):
                    raise
                except Exception as e:  # one broken site must never block the run
                    status, detail = "failed", f"{type(e).__name__}: {e}"[:300]

            if status == "ok":
                s.checked += 1
                days = sch["intervals_days"].get(company["priority"], 7)
                conn.execute("UPDATE companies SET last_checked=?, last_ok=?, next_due=?, fail_count=0, "
                             "paused_until=NULL, last_error='' WHERE id=?",
                             (nows, nows, iso(now + timedelta(days=days)), company["id"]))
            elif status == "skipped":
                s.skipped += 1
                s.failures.append({"company": company["name"], "error": detail, "paused": False})
            else:
                s.checked += 1
                s.failed += 1
                fails = company["fail_count"] + 1
                paused = None
                nxt = now + timedelta(days=1)
                if fails >= sch["breaker_threshold"]:
                    days = min(30, sch["breaker_pause_days"] * 2 ** (fails - sch["breaker_threshold"]))
                    paused = iso(now + timedelta(days=days))
                    nxt = now + timedelta(days=days)
                conn.execute("UPDATE companies SET last_checked=?, next_due=?, fail_count=?, paused_until=?, last_error=? WHERE id=?",
                             (nows, iso(nxt), fails, paused, detail, company["id"]))
                s.failures.append({"company": company["name"], "error": detail, "paused": bool(paused)})
            conn.execute("INSERT OR REPLACE INTO run_items(run_id,company_id,status,detail) VALUES(?,?,?,?)",
                         (run_id, company["id"], status, detail))
            conn.commit()                       # checkpoint after every company
    except (KeyboardInterrupt, SystemExit):
        conn.execute("UPDATE runs SET status='interrupted' WHERE id=?", (run_id,))
        conn.commit()
        raise

    evaluate_all(conn, profile, cities, cfg, now)
    # totals for a resumed run include the part that ran before the interruption
    tot = conn.execute("SELECT COUNT(*) FROM job_events WHERE run_id=? AND event IN ('new','reposted')", (run_id,)).fetchone()[0]
    s.new = tot
    s.text = (f"{s.checked} checked, {s.failed} failed, {s.skipped} skipped (no cached data), "
              f"{s.new} new roles, {s.edited} edited, {s.closed} closed, {s.reopened} reopened"
              + (" [baseline run]" if baseline else "") + (" [resumed]" if resumed else ""))
    conn.execute("UPDATE runs SET status='done', finished=?, checked=?, failed=?, skipped=?, new_count=?, edited_count=?, "
                 "closed_count=?, reopened_count=?, summary=? WHERE id=?",
                 (iso(now), s.checked, s.failed, s.skipped, s.new, s.edited, s.closed, s.reopened, s.text, run_id))
    conn.commit()
    return s


def needs_attention(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    rows = conn.execute("SELECT name, fail_count, paused_until, last_error FROM companies "
                        "WHERE fail_count>0 ORDER BY fail_count DESC").fetchall()
    return [{"company": r["name"], "failures": r["fail_count"], "last_error": r["last_error"],
             "paused_until": r["paused_until"],
             "paused": bool(r["paused_until"] and parse_iso(r["paused_until"]) > now)} for r in rows]
