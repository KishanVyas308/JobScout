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
