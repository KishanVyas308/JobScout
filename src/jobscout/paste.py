"""Paste-to-lead: any WhatsApp / Telegram / LinkedIn / placement-cell text becomes a lead.

Nothing is fetched. Links in the text are stored for the user to open themselves. Every lead also
snowballs: its company is added to your list (without an ATS) so it is remembered.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime

from .config import iso
from .layers import l3_normalise, l4_identity
from .packs import CityDB, Taxonomy
from .scheduler.runner import evaluate_all

ROLE_WORDS = re.compile(r"developer|engineer|intern|trainee|tester|qa\b|sdet|analyst|programmer|devops|designer|support|fresher|architect|manager|consultant|executive|lead\b|sde", re.I)
_LABEL = r"\s*[:\-–]\s*"


def _label(text: str, names: str) -> str | None:
    m = re.search(rf"(?im)^\W*(?:{names}){_LABEL}(.+)$", text)
    return m.group(1).strip(" *_`") if m else None


def parse_post(text: str) -> dict:
    t = text.strip()
    company = _label(t, "company|organi[sz]ation|firm|employer")
    if not company:
        m = re.search(r"(?m)^\W*([A-Z][\w&.\- ]{2,40}?)\s+(?:is|are)\s+(?:hiring|looking for|recruiting)", t)
        if not m:
            m = re.search(r"(?i:hiring|openings?|vacanc(?:y|ies))\s+(?:at|in|for)\s+([A-Z][\w&.\-]+(?: [A-Z][\w&.\-]+){0,3})", t)
        company = m.group(1).strip() if m else None
    title = _label(t, "role|position|designation|job title|post|opening|hiring for|profile")
    if not title:
        for line in t.splitlines():
            if ROLE_WORDS.search(line) and len(line.strip()) < 120:
                title = re.sub(r"^\W+|\W+$", "", line)
                break
    if not title:
        title = (t.splitlines() or ["Pasted lead"])[0][:80]
    location = _label(t, "location|city|place|venue|work location")
    return {
        "company": company, "title": title[:140], "location": location or "",
        "emails": sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", t))),
        "phones": sorted(set(re.findall(r"(?<!\d)(?:\+91[- ]?)?[6-9]\d{9}(?!\d)", t))),
        "urls": re.findall(r"https?://[^\s)>\]]+", t),
    }


def _company_from_listing(text: str, cities: CityDB) -> str | None:
    """Alert-style lines: 'Orbit Demo Labs - Ahmedabad' -> the part before the dash, if the rest is a known city."""
    for line in text.splitlines():
        m = re.match(r"^\W*(.{3,60}?)\s+[-–|·]\s+(.{2,60})$", line.strip())
        if m and cities.resolve(m.group(2))["cities"] and not ROLE_WORDS.search(m.group(1)):
            return m.group(1).strip()
    return None


def add_lead(conn: sqlite3.Connection, text: str, now: datetime, *, company_hint: str | None = None,
             source: str = "paste", url_hint: str = "", profile: dict | None = None, cfg: dict | None = None) -> dict:
    cities, tax = CityDB.load(), Taxonomy.load()
    p = parse_post(text)
    p_city = cities.resolve(p["location"] or text[:600])["cities"]
    name = (company_hint or p["company"] or _company_from_listing(text, cities) or "Unknown (pasted)").strip()[:80]
    if not conn.execute("SELECT 1 FROM companies WHERE name=?", (name,)).fetchone():
        conn.execute("INSERT INTO companies(name,city,added_via,priority) VALUES(?,?,?,?)",
                     (name, p_city[0] if p_city else "", "snowball", "normal"))
    comp = dict(conn.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone())
    url = url_hint or (p["urls"][0] if p["urls"] else "")
    desc = text + ("\nPhone/WhatsApp: " + ", ".join(p["phones"]) if p["phones"] else "")
    norm = l3_normalise.normalise_job(
        {"title": p["title"], "location": p["location"] or (", ".join(p_city)), "description": desc, "url": url},
        comp, cities, tax)
    norm["kind"] = "lead"
    norm["contacts"] = {"emails": p["emails"], "phones": p["phones"], "urls": p["urls"]}
    ext = hashlib.sha1(re.sub(r"\s+", " ", text.lower()).strip().encode()).hexdigest()[:16]
    fp, ev = l4_identity.upsert_job(conn, comp["id"], source, ext, norm, 0, iso(now))
    conn.commit()
    out = {"id": fp[:10], "fingerprint": fp, "event": ev, "company": name, "title": p["title"],
           "cities": norm["cities"], "contacts": norm["contacts"]}
    if profile is not None and cfg is not None:
        evaluate_all(conn, profile, cities, cfg, now)
        conn.commit()
        e = conn.execute("SELECT * FROM evaluations WHERE fingerprint=?", (fp,)).fetchone()
        if e:
            out.update(score=e["score"], passed=bool(e["passed"]),
                       exclusions=[x["message"] for x in json.loads(e["exclusions"])],
                       trust=json.loads(e["trust"]))
    return out
