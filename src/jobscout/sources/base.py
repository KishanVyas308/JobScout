"""Adapter contract. Every adapter declares the hosts it may contact (enforced by net.Fetcher)."""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass
class RawJob:
    ext_id: str
    title: str
    location: str = ""
    url: str = ""
    description: str = ""
    posted_at: str | None = None
    department: str = ""
    kind: str = "job"                 # job | lead (e.g. "email your CV", walk-in notice)
    company_name: str = ""            # feeds list many employers; ATS/careers adapters leave this empty


@dataclass
class Collected:
    jobs: list[RawJob]
    snapshot: str | None = None       # careers pages: normalised page text for the change detector
    page_changes: list[str] = field(default_factory=list)


class Adapter:
    name = ""
    hosts: tuple[str, ...] = ()       # static hosts this adapter may contact
    dynamic_hosts = False             # True when the host comes from the company's own careers_url
    documented_api = True             # public JSON API intended for programmatic reads (robots.txt not consulted)
    source_card = ""                  # docs/sources/<name>.md

    def url(self, company: dict) -> str:
        raise NotImplementedError

    def parse(self, text: str, company: dict) -> list[RawJob]:
        raise NotImplementedError

    def hosts_for(self, company: dict) -> set[str]:
        h = set(self.hosts)
        if self.dynamic_hosts and company.get("careers_url"):
            h.add((urlparse(company["careers_url"]).hostname or "").lower())
        return h

    def collect(self, fetcher, company: dict, prev_snapshot: str | None = None) -> Collected:
        resp = fetcher.get(self.url(company), documented_api=self.documented_api)
        return Collected(self.parse(resp.text, company))
