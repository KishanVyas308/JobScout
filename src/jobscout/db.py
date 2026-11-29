"""Local SQLite storage."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  website TEXT DEFAULT '', careers_url TEXT DEFAULT '',
  ats TEXT DEFAULT '', ats_token TEXT DEFAULT '',
  city TEXT DEFAULT '', type TEXT DEFAULT 'unknown',
  priority TEXT DEFAULT 'normal',          -- watch | normal | quiet
  added_via TEXT DEFAULT 'manual',
  last_checked TEXT, last_ok TEXT, next_due TEXT,
  fail_count INTEGER DEFAULT 0, paused_until TEXT, last_error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS jobs(
  fingerprint TEXT PRIMARY KEY,
  company_id INTEGER NOT NULL, source TEXT NOT NULL, ext_id TEXT NOT NULL,
  title TEXT, ntitle TEXT, city_key TEXT, url TEXT, alt_urls TEXT DEFAULT '[]',
  first_seen TEXT, last_seen TEXT, first_seen_run INTEGER,
  status TEXT DEFAULT 'open', closed_at TEXT, reopened_at TEXT,
  posted_at TEXT, data TEXT
);
CREATE INDEX IF NOT EXISTS jobs_company ON jobs(company_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_ext ON jobs(company_id, ext_id);
CREATE TABLE IF NOT EXISTS job_events(
  id INTEGER PRIMARY KEY, fingerprint TEXT, run_id INTEGER, event TEXT, detail TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, started TEXT, finished TEXT, status TEXT,   -- running|done|interrupted
  baseline INTEGER DEFAULT 0, offline INTEGER DEFAULT 0,
  checked INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0,
  new_count INTEGER DEFAULT 0, edited_count INTEGER DEFAULT 0,
  closed_count INTEGER DEFAULT 0, reopened_count INTEGER DEFAULT 0, summary TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS run_items(
  run_id INTEGER, company_id INTEGER, status TEXT, detail TEXT DEFAULT '',
  PRIMARY KEY(run_id, company_id)
);
CREATE TABLE IF NOT EXISTS page_snapshots(
  company_id INTEGER PRIMARY KEY, text TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS evaluations(
  fingerprint TEXT PRIMARY KEY, score INTEGER, passed INTEGER,
  exclusions TEXT, warnings TEXT, breakdown TEXT, trust TEXT, evaluated_at TEXT
);
CREATE TABLE IF NOT EXISTS shown(
  fingerprint TEXT PRIMARY KEY, first_shown TEXT, last_shown TEXT, count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS actions(
  id INTEGER PRIMARY KEY, fingerprint TEXT, kind TEXT,   -- skip | snooze
  reason TEXT DEFAULT '', until TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS connections(
  id INTEGER PRIMARY KEY, name TEXT, company TEXT, ncompany TEXT, position TEXT, email TEXT, connected_on TEXT
);
CREATE INDEX IF NOT EXISTS conn_co ON connections(ncompany);
CREATE TABLE IF NOT EXISTS meta(
  key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS answers(
  key TEXT PRIMARY KEY, value TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS applications(
  fingerprint TEXT PRIMARY KEY, company_id INTEGER,
  status TEXT,   -- saved|applied|referred|interviewing|offer|closed
  applied_at TEXT, followup_at TEXT, notes TEXT DEFAULT '', updated_at TEXT
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn
