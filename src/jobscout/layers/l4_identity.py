"""L4 — job identity, repost detection and baseline-plus-diff history.

A job is found by (company, source posting id) first, so a city or pay edit is an *edit*, not a new job.
Otherwise by (company, normalised title, city): an open match from another source is a duplicate,
a closed match is a repost and keeps its original first_seen.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from ..textutil import norm_title

TRACKED = ("title", "city_key", "pay", "exp", "bond", "skills", "batches")


def _ntitle(norm: dict) -> str:
    """Feeds list many employers under one pseudo-company, so the employer is part of the identity key."""
    key = norm.get("employer_key")
    return norm_title(norm["title"]) + (f" @{key}" if key else "")


def fingerprint(company_id: int, title: str, city_key: str, ext_id: str) -> str:
    return hashlib.sha1(f"{company_id}|{norm_title(title)}|{city_key}|{ext_id}".encode()).hexdigest()


def tracked_view(norm: dict) -> dict:
    return {
        "title": norm["title"],
        "city_key": norm["city_key"],
        "pay": [(norm["stipend"] or {}).get("annual_max"), (norm["ctc"] or {}).get("annual_max"),
                (norm["stipend"] or {}).get("annual_min"), (norm["ctc"] or {}).get("annual_min")],
        "exp": [norm["exp"]["min"], norm["exp"]["max"]],
        "bond": [norm["bond"]["has_bond"], norm["bond"]["bond_months"]],
        "skills": sorted(norm["skills"]),
        "batches": norm["eligibility"]["batches"],
    }


def changed_fields(old: dict, new: dict) -> list[str]:
    a, b = tracked_view(old), tracked_view(new)
    return [k for k in TRACKED if a[k] != b[k]]


def _event(conn: sqlite3.Connection, fp: str, run_id: int, event: str, detail: str, now: str) -> None:
    conn.execute("INSERT INTO job_events(fingerprint,run_id,event,detail,at) VALUES(?,?,?,?,?)",
                 (fp, run_id, event, detail, now))


def upsert_job(conn: sqlite3.Connection, company_id: int, source: str, ext_id: str, norm: dict,
               run_id: int, now: str) -> tuple[str, str]:
    """Insert or update one job. Returns (fingerprint, event) with event in
    new | edited | reopened | reposted | duplicate | unchanged."""
    row = conn.execute("SELECT * FROM jobs WHERE company_id=? AND ext_id=?", (company_id, ext_id)).fetchone()
    nt = _ntitle(norm)
    blob = json.dumps(norm, ensure_ascii=False)
    if row:
        fp = row["fingerprint"]
        old = json.loads(row["data"])
        diff = changed_fields(old, norm)
        if row["status"] == "closed":
            conn.execute("UPDATE jobs SET status='open', closed_at=NULL, reopened_at=?, last_seen=?, data=?, title=?, "
                         "ntitle=?, city_key=?, url=? WHERE fingerprint=?",
                         (now, now, blob, norm["title"], nt, norm["city_key"], norm["url"], fp))
            _event(conn, fp, run_id, "reopened", "", now)
            return fp, "reopened"
        conn.execute("UPDATE jobs SET last_seen=?, data=?, title=?, ntitle=?, city_key=?, url=? WHERE fingerprint=?",
                     (now, blob, norm["title"], nt, norm["city_key"], norm["url"], fp))
        if diff:
            _event(conn, fp, run_id, "edited", ",".join(diff), now)
            return fp, "edited"
        return fp, "unchanged"

    twin = conn.execute("SELECT * FROM jobs WHERE company_id=? AND ntitle=? AND city_key=? ORDER BY first_seen LIMIT 1",
                        (company_id, nt, norm["city_key"])).fetchone()
    if twin:
        fp = twin["fingerprint"]
        if twin["status"] == "open":
            alts = json.loads(twin["alt_urls"] or "[]")
            if norm["url"] and norm["url"] not in alts and norm["url"] != twin["url"]:
                alts.append(norm["url"])
            conn.execute("UPDATE jobs SET last_seen=?, alt_urls=? WHERE fingerprint=?", (now, json.dumps(alts), fp))
            return fp, "duplicate"
        conn.execute("UPDATE jobs SET status='open', closed_at=NULL, reopened_at=?, last_seen=?, ext_id=?, source=?, "
                     "url=?, data=? WHERE fingerprint=?", (now, now, ext_id, source, norm["url"], blob, fp))
        _event(conn, fp, run_id, "reposted", "", now)
        return fp, "reposted"

    fp = fingerprint(company_id, norm["title"], norm["city_key"], ext_id)
    conn.execute(
        "INSERT INTO jobs(fingerprint,company_id,source,ext_id,title,ntitle,city_key,url,first_seen,last_seen,"
        "first_seen_run,status,posted_at,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,'open',?,?)",
        (fp, company_id, source, ext_id, norm["title"], nt, norm["city_key"], norm["url"], now, now, run_id,
         norm.get("posted_at"), blob))
    _event(conn, fp, run_id, "new", "", now)
    return fp, "new"


def close_unseen(conn: sqlite3.Connection, company_id: int, source: str, seen: set[str], run_id: int, now: str) -> int:
    rows = conn.execute("SELECT fingerprint FROM jobs WHERE company_id=? AND source=? AND status='open'",
                        (company_id, source)).fetchall()
    n = 0
    for r in rows:
        if r["fingerprint"] not in seen:
            conn.execute("UPDATE jobs SET status='closed', closed_at=? WHERE fingerprint=?", (now, r["fingerprint"]))
            _event(conn, r["fingerprint"], run_id, "closed", "", now)
            n += 1
    return n


def repost_count(conn: sqlite3.Connection, fp: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM job_events WHERE fingerprint=? AND event='reposted'", (fp,)).fetchone()[0]
