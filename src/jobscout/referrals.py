"""Referral matching from the user's own LinkedIn connections export (a CSV they downloaded themselves).

Local only: nothing is fetched, nothing is sent. The output is a draft the user reviews and sends.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from pathlib import Path

_SUFFIX = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|incorporated|corp|corporation|technologies|technology|"
                     r"solutions|software|systems|infotech|labs|india|co)\b\.?", re.I)


def norm_company(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _SUFFIX.sub(" ", (name or "").lower())).strip()


def import_linkedin_csv(conn: sqlite3.Connection, path: Path) -> dict:
    """LinkedIn's export has a few note lines before the header; find the header, then read rows."""
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    start = next((i for i, l in enumerate(lines) if l.lower().startswith("first name")), None)
    if start is None:
        raise ValueError("this does not look like a LinkedIn connections export (no 'First Name' header)")
    rows = list(csv.DictReader(lines[start:]))
    conn.execute("DELETE FROM connections")
    n = 0
    for r in rows:
        company = (r.get("Company") or "").strip()
        name = f"{(r.get('First Name') or '').strip()} {(r.get('Last Name') or '').strip()}".strip()
        if not company or not name:
            continue
        conn.execute("INSERT INTO connections(name,company,ncompany,position,email,connected_on) VALUES(?,?,?,?,?,?)",
                     (name, company, norm_company(company), (r.get("Position") or "").strip(),
                      (r.get("Email Address") or "").strip(), (r.get("Connected On") or "").strip()))
        n += 1
    conn.commit()
    return {"rows": len(rows), "imported": n, "companies": conn.execute("SELECT COUNT(DISTINCT ncompany) FROM connections").fetchone()[0]}


def match(conn: sqlite3.Connection, company: str, limit: int = 5) -> list[dict]:
    key = norm_company(company)
    if not key or key.startswith("unknown"):
        return []
    rows = conn.execute("SELECT name,position,connected_on FROM connections WHERE ncompany=? ORDER BY connected_on DESC LIMIT ?",
                        (key, limit)).fetchall()
    return [dict(r) for r in rows]


def draft_ask(contact: dict, job_title: str, company: str, my_name: str = "") -> str:
    first = contact["name"].split()[0]
    return (f"Hi {first}, hope you're doing well. I noticed {company} has an opening for {job_title}. "
            "I think my background fits and I'd value your honest view of the team. "
            "If you're comfortable referring me, I can send my resume and a short note you can forward; "
            "if not, no worries at all.\n" + (f"Thanks, {my_name}" if my_name else "Thanks"))
