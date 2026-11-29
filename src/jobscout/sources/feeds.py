"""Remote job feeds (public, no key): Remotive and RemoteOK. Opt in with `jobscout feed enable`.

Both ask for attribution: leads from them are shown 'via Remotive' / 'via RemoteOK' and link to the original post.
Only entries open to India (India, Asia/APAC, worldwide, anywhere) are kept. Remote roles are hidden anyway
unless your profile opts in, because many remote fresher offers are fake or fee-based.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from .base import Adapter, RawJob

_OPEN_TO_INDIA = re.compile(r"india|asia|apac|worldwide|anywhere|global|^\s*$", re.I)


class Remotive(Adapter):
    name = "remotive"
    hosts = ("remotive.com",)
    source_card = "docs/sources/remotive.md"

    def url(self, company):
        return "https://remotive.com/api/remote-jobs?category=software-dev"

    def parse(self, text, company):
        out = []
        for j in json.loads(text).get("jobs", []):
            loc = j.get("candidate_required_location", "") or ""
            if not _OPEN_TO_INDIA.search(loc):
                continue
            out.append(RawJob(ext_id=str(j["id"]), title=j.get("title", ""), location=f"Remote ({loc})" if loc else "Remote",
                              url=j.get("url", ""), description=j.get("description", "") or "",
                              posted_at=(j.get("publication_date") or "")[:10] or None,
                              department=j.get("category", ""), company_name=j.get("company_name", "")))
        return out


class RemoteOK(Adapter):
    name = "remoteok"
    hosts = ("remoteok.com",)
    source_card = "docs/sources/remoteok.md"

    def url(self, company):
        return "https://remoteok.com/api"

    def parse(self, text, company):
        out = []
        for j in json.loads(text):
            if not isinstance(j, dict) or "legal" in j or not j.get("id"):
                continue            # first element is a legal notice, not a job
            loc = j.get("location", "") or ""
            if not _OPEN_TO_INDIA.search(loc):
                continue
            ts = j.get("epoch")
            out.append(RawJob(ext_id=str(j["id"]), title=j.get("position", ""), location=f"Remote ({loc})" if loc else "Remote",
                              url=j.get("url") or j.get("apply_url", ""), description=j.get("description", "") or "",
                              posted_at=datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else None,
                              company_name=j.get("company", "")))
        return out
