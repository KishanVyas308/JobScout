"""Company careers pages: JobPosting JSON-LD, 'email your CV' / walk-in leads, and a change detector.

This is the main source for small tier-2 companies that use no ATS. The host is the company's own
careers_url, which the user supplied; robots.txt is consulted for it (it is not a documented API).
"""
from __future__ import annotations

import hashlib
import json
import re

from ..textutil import strip_html
from .base import Adapter, Collected, RawJob

_LD = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
_CV = re.compile(r"(e-?mail|send|mail|share|drop|forward)[^.\n]{0,80}\b(cv|resume|résumé)\b|\b(cv|resume)\b[^.\n]{0,60}(to|at)\s+\S+@", re.I)
_WALKIN = re.compile(r"walk[- ]?in", re.I)


def _iter_ld(obj):
    if isinstance(obj, list):
        for o in obj:
            yield from _iter_ld(o)
    elif isinstance(obj, dict):
        if "@graph" in obj:
            yield from _iter_ld(obj["@graph"])
        t = obj.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            yield obj


def _loc(jp: dict) -> str:
    locs = jp.get("jobLocation") or []
    if isinstance(locs, dict):
        locs = [locs]
    names = []
    for l in locs:
        a = (l or {}).get("address") or {}
        if isinstance(a, dict):
            names.append(a.get("addressLocality") or a.get("addressRegion") or "")
    if jp.get("jobLocationType") == "TELECOMMUTE":
        names.append("Remote")
    return " / ".join(n for n in names if n)


# ---- openings listed as plain text (no JSON-LD): anchored to a section heading and to Apply/View card endings
_SECTION_START = re.compile(r"^(?:(?:current|open|available|latest)\s+(?:openings?|positions?|roles?|vacanc(?:y|ies)|jobs)|"
                            r"job openings?|careers? openings?|we(?:'|’)?re hiring|we are hiring)\W*$", re.I)
_SECTION_END = re.compile(r"^(?:benefits?\b|why (?:join|work)|life at|our (?:culture|values)|culture\b|testimonials?|faqs?\b|"
                          r"frequently asked|hiring process|how we hire|perks|don(?:'|’)?t see your role|what (?:our|employees)|"
                          r"(?:benefits|perks) of working)", re.I)
_CARD_END = re.compile(r"^(?:apply(?: now| here| for this job)?|view(?: details| job| role| opening)?|read more|learn more|know more|details)\W*$", re.I)
_META = re.compile(r"^(?:position|experience|location|job type|type|qualification|vacanc(?:y|ies)|openings?|department|salary|"
                   r"no\.? of (?:positions|vacancies)|skills?|notice)\s*[:\-]|[•|·]", re.I)
_CTA = re.compile(r"^(?:apply|view|introduce yourself|submit|send|upload|explore|contact|share)\b", re.I)


def extract_openings(lines: list[str], company_city: str = "") -> list[RawJob]:
    """Openings printed as text cards: [title (maybe wrapped)] [meta lines...] [Apply|View]. Conservative by design:
    nothing is extracted outside an 'Open positions'-style section, so testimonials and nav items never become jobs."""
    out: dict[str, RawJob] = {}
    i, n = 0, len(lines)
    while i < n:
        if not (len(lines[i]) <= 40 and _SECTION_START.match(lines[i].strip())):
            i += 1
            continue
        j, card = i + 1, []
        while j < n and j - i < 120 and not _SECTION_END.match(lines[j].strip()):
            ln = lines[j].strip()
            j += 1
            if not ln:
                continue
            if not _CARD_END.match(ln):
                card.append(ln)
                continue
            job = _card_to_job(card, company_city)
            if job:
                out.setdefault(job.ext_id, job)
            card = []
        i = j
    return list(out.values())


def _card_to_job(card: list[str], company_city: str) -> RawJob | None:
    card = [l for l in card if not (len(l.split()) > 11 or l.endswith((".", "!")))]   # intro sentences are not titles
    title_parts: list[str] = []
    meta: list[str] = []
    for l in card:
        if meta or _META.search(l):
            meta.append(l)
        elif len(title_parts) < 3:
            title_parts.append(l)
    title = " ".join(title_parts).strip()
    if not title or len(title) > 90 or len(title.split()) > 10 or _CTA.match(title) or title.endswith((".", ":")):
        return None
    location = ""
    for m in meta:
        mm = re.match(r"(?i)location\s*[:\-]\s*(.+)", m)
        if mm:
            location = mm.group(1).strip()
        elif re.search(r"[•|·]", m) and not location:
            location = m
    return RawJob(ext_id="page-" + hashlib.sha1(f"{title.lower()}|{location.lower()}".encode()).hexdigest()[:10],
                  title=title, location=location or company_city,
                  description="[Listed as text on the company's careers page; check the posting itself.]\n" + "\n".join(meta))


class CareersPage(Adapter):
    name = "careers"
    hosts = ()
    dynamic_hosts = True
    documented_api = False
    source_card = "docs/sources/careers.md"

    def url(self, company):
        return company["careers_url"]

    def parse(self, text, company):
        jobs: list[RawJob] = []
        for block in _LD.findall(text):
            try:
                data = json.loads(block)
            except ValueError:
                continue
            for jp in _iter_ld(data):
                ident = jp.get("identifier")
                ident = ident.get("value") if isinstance(ident, dict) else ident
                title = jp.get("title", "")
                ext = str(ident or jp.get("url") or hashlib.sha1(title.encode()).hexdigest()[:12])
                jobs.append(RawJob(ext_id=ext, title=title, location=_loc(jp), url=jp.get("url") or company["careers_url"],
                                   description=jp.get("description", "") or "", posted_at=(jp.get("datePosted") or "")[:10] or None))
        page = strip_html(re.sub(_LD, "", text))
        have = {j.title.lower() for j in jobs}
        for j in extract_openings([l for l in page.split("\n") if l.strip()], company.get("city", "")):
            if j.title.lower() not in have:
                j.url = company["careers_url"]
                jobs.append(j)
        for line in page.split("\n"):
            if _CV.search(line) or _WALKIN.search(line):
                kind = "Walk-in drive" if _WALKIN.search(line) else "Send-your-CV opening"
                jobs.append(RawJob(
                    ext_id="lead-" + hashlib.sha1(line.strip().lower().encode()).hexdigest()[:10],
                    title=f"{kind} (see careers page)", location=company.get("city", ""),
                    url=company["careers_url"], description=line.strip(), kind="lead"))
        return jobs

    def collect(self, fetcher, company, prev_snapshot=None):
        resp = fetcher.get(self.url(company), documented_api=False)
        text = resp.text
        page = strip_html(re.sub(_LD, "", text))
        lines = [l for l in page.split("\n") if l.strip()]
        changes: list[str] = []
        if prev_snapshot is not None:
            old = set(prev_snapshot.split("\n"))
            changes = [l for l in lines if l not in old]
        return Collected(self.parse(text, company), snapshot="\n".join(lines), page_changes=changes)
