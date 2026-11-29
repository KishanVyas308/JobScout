"""L1 discovery: grow your own company list.

* Overpass (OpenStreetMap): IT offices in a city. Public, no key, ODbL licence; cached and rarely run.
* ATS / careers detection from a company's own homepage.
Parsing is pure and fixture-tested; only `fetch_*` helpers use net.Fetcher (allowlisted, cached).
"""
from __future__ import annotations

import json
import re
import sqlite3
from urllib.parse import quote, urljoin, urlparse

OVERPASS_HOST = "overpass-api.de"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def overpass_query(city: str) -> str:
    safe = re.sub(r"[^A-Za-z .\-]", "", city).strip()
    if not safe:
        raise ValueError("city name must contain letters")
    return (f'[out:json][timeout:25];area["name"="{safe}"]["boundary"="administrative"]->.a;'
            '(node["office"="it"](area.a);way["office"="it"](area.a););out tags center 200;')


def overpass_url(city: str) -> str:
    return f"{OVERPASS_URL}?data={quote(overpass_query(city))}"


def parse_overpass(text: str) -> list[dict]:
    seen, out = set(), []
    for el in json.loads(text).get("elements", []):
        t = el.get("tags") or {}
        name = (t.get("name") or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        site = t.get("website") or t.get("contact:website") or ""
        out.append({"name": name, "website": site if site.startswith(("http://", "https://")) else ""})
    return out


def add_discovered(conn: sqlite3.Connection, rows: list[dict], city: str, via: str = "osm") -> int:
    n = 0
    for r in rows:
        if conn.execute("SELECT 1 FROM companies WHERE name=?", (r["name"],)).fetchone():
            continue
        conn.execute("INSERT INTO companies(name,website,city,added_via,priority) VALUES(?,?,?,?,'quiet')",
                     (r["name"], r["website"], city, via))
        n += 1
    conn.commit()
    return n


_ATS_PATTERNS = [
    ("greenhouse", r"(?:boards|job-boards)\.greenhouse\.io/(?!embed)([A-Za-z0-9_-]+)"),
    ("greenhouse", r"greenhouse\.io/embed/job_board\?for=([A-Za-z0-9_-]+)"),
    ("lever", r"jobs\.lever\.co/([A-Za-z0-9_.-]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)"),
]
_CAREER_HINT = re.compile(r"career|jobs|join[- ](?:us|our[- ]team|the[- ]team)|work[- ](?:with|at)[- ]|we[- ]re[- ]hiring|hiring|openings|"
                          r"opportunit|vacanc|internships?\b|life[- ]at[- ]", re.I)
COMMON_PATHS = ("/careers", "/career", "/jobs", "/join-us")
_CAREER_BODY = re.compile(r"career|opening|vacanc|apply|position|job", re.I)


def detect_ats(html: str, base_url: str = "") -> dict:
    """Find a known ATS board, else a careers link, in a company's homepage HTML."""
    for ats, rx in _ATS_PATTERNS:
        m = re.search(rx, html)
        if m:
            return {"ats": ats, "ats_token": m.group(1), "careers_url": ""}
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        href, label = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
        if _CAREER_HINT.search(href) or _CAREER_HINT.search(label):
            url = urljoin(base_url, href)
            if urlparse(url).scheme in ("http", "https"):
                return {"ats": "careers", "ats_token": "", "careers_url": url}
    return {}


def apply_detection(conn: sqlite3.Connection, company_id: int, found: dict) -> bool:
    if not found:
        return False
    conn.execute("UPDATE companies SET ats=?, ats_token=?, careers_url=? WHERE id=?",
                 (found["ats"], found["ats_token"], found["careers_url"], company_id))
    conn.commit()
    return True
