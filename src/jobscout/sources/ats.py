"""Greenhouse, Lever and Ashby public job-board adapters (no key, no login)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .base import Adapter, RawJob


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError as e:
        raise ValueError(f"response was not JSON: {e}") from e


class Greenhouse(Adapter):
    name = "greenhouse"
    hosts = ("boards-api.greenhouse.io",)
    source_card = "docs/sources/greenhouse.md"

    def url(self, company):
        return f"https://boards-api.greenhouse.io/v1/boards/{company['ats_token']}/jobs?content=true"

    def parse(self, text, company):
        out = []
        for j in _json(text).get("jobs", []):
            out.append(RawJob(
                ext_id=str(j["id"]), title=j.get("title", ""),
                location=(j.get("location") or {}).get("name", ""),
                url=j.get("absolute_url", ""), description=j.get("content", "") or "",
                posted_at=(j.get("updated_at") or "")[:10] or None,
                department=((j.get("departments") or [{}])[0] or {}).get("name", ""),
            ))
        return out


class Lever(Adapter):
    name = "lever"
    hosts = ("api.lever.co",)
    source_card = "docs/sources/lever.md"

    def url(self, company):
        return f"https://api.lever.co/v0/postings/{company['ats_token']}?mode=json"

    def parse(self, text, company):
        out = []
        for j in _json(text):
            cat = j.get("categories") or {}
            ts = j.get("createdAt")
            posted = datetime.fromtimestamp(ts / 1000, timezone.utc).date().isoformat() if ts else None
            desc = j.get("descriptionPlain") or j.get("description") or ""
            for lst in j.get("lists", []) or []:
                desc += f"\n{lst.get('text', '')}\n{lst.get('content', '')}"
            out.append(RawJob(
                ext_id=j["id"], title=j.get("text", ""), location=cat.get("location", "") or "",
                url=j.get("hostedUrl", ""), description=desc, posted_at=posted,
                department=cat.get("team", "") or "",
            ))
        return out


class Ashby(Adapter):
    name = "ashby"
    hosts = ("api.ashbyhq.com",)
    source_card = "docs/sources/ashby.md"

    def url(self, company):
        return f"https://api.ashbyhq.com/posting-api/job-board/{company['ats_token']}"

    def parse(self, text, company):
        out = []
        for j in _json(text).get("jobs", []):
            loc = j.get("location", "") or ""
            if j.get("isRemote") and "remote" not in loc.lower():
                loc = f"{loc} (Remote)".strip()
            out.append(RawJob(
                ext_id=j["id"], title=j.get("title", ""), location=loc, url=j.get("jobUrl", ""),
                description=j.get("descriptionPlain") or j.get("descriptionHtml") or "",
                posted_at=(j.get("publishedAt") or "")[:10] or None, department=j.get("department", "") or "",
            ))
        return out
