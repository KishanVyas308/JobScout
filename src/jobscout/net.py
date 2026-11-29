"""The only module that touches the network.

Guarantees (each covered by tests/test_guards.py):
  * only hosts on the allowlist are contacted, including after redirects;
  * requests carry only User-Agent and Accept headers: nothing that identifies or authenticates the user;
  * robots.txt is honoured for every non-documented-API request;
  * per-host rate limit, response cache, bounded retries;
  * offline mode never opens a socket.
This file must not read environment variables.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from .config import USER_AGENT

MAX_BYTES = 30_000_000   # real boards with full descriptions exceed 5 MB; bigger than this is refused, never truncated


class NetError(Exception):
    pass


class HostNotAllowed(NetError):
    pass


class OfflineMiss(NetError):
    pass


class RobotsDisallowed(NetError):
    pass


class FetchError(NetError):
    pass


@dataclass
class Response:
    url: str
    status: int
    text: str
    from_cache: bool = False


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


class _AllowlistRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed: set[str]):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if host_of(newurl) not in self.allowed:
            raise HostNotAllowed(f"redirect to non-allowlisted host {host_of(newurl)!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def cache_key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:40]


class Fetcher:
    def __init__(
        self,
        cache_dir: Path,
        allowed_hosts: set[str],
        *,
        offline: bool = False,
        min_interval: float = 1.0,
        timeout: float = 20,
        retries: int = 2,
        cache_ttl_hours: float = 20,
        opener=None,
        sleep=time.sleep,
        monotonic=time.monotonic,
        wall=time.time,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.allowed = {h.lower() for h in allowed_hosts}
        self.offline = offline
        self.min_interval = min_interval
        self.timeout = timeout
        self.retries = retries
        self.ttl = cache_ttl_hours * 3600
        self._sleep = sleep
        self._mono = monotonic
        self._wall = wall
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._opener = opener or urllib.request.build_opener(_AllowlistRedirect(self.allowed)).open
        self.requests_made = 0

    # ---- cache -------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / f"{cache_key(url)}.json"

    def read_cache(self, url: str) -> dict | None:
        p = self._cache_path(url)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return None

    def write_cache(self, url: str, status: int, body: str) -> None:
        self._cache_path(url).write_text(
            json.dumps({"url": url, "fetched_at": self._wall(), "status": status, "body": body})
        )

    # ---- guards ------------------------------------------------------
    def _check_host(self, url: str) -> str:
        u = urlparse(url)
        if u.scheme not in ("http", "https"):
            raise HostNotAllowed(f"scheme {u.scheme!r} not allowed")
        h = (u.hostname or "").lower()
        if h not in self.allowed:
            raise HostNotAllowed(f"host {h!r} is not on the network allowlist")
        return h

    def _throttle(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            wait = self.min_interval - (self._mono() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._mono()

    def _raw(self, url: str) -> tuple[int, str]:
        host = self._check_host(url)
        last_err: Exception | None = None
        for attempt in range(self.retries + 1):
            self._throttle(host)
            self.requests_made += 1
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"}
            )
            try:
                with self._opener(req, timeout=self.timeout) as r:
                    status = getattr(r, "status", 200)
                    raw = r.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise FetchError(f"{url}: response larger than {MAX_BYTES // 1_000_000} MB; refusing to use a truncated copy")
                    return status, raw.decode("utf-8", errors="replace")
            except (HostNotAllowed, FetchError):
                raise
            except urllib.error.HTTPError as e:
                if e.code in (429,) or e.code >= 500:
                    last_err = e
                else:
                    return e.code, ""
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = e
            if attempt < self.retries:
                self._sleep(min(2 ** attempt, 8))
        raise FetchError(f"{url}: {last_err}")

    def _robots_ok(self, url: str) -> bool:
        if self.offline:
            return True
        host = host_of(url)
        if host not in self._robots:
            robots_url = f"{urlparse(url).scheme}://{host}/robots.txt"
            rp: RobotFileParser | None = RobotFileParser()
            try:
                status, body = self._raw(robots_url)
                if status in (401, 403):
                    rp = None  # explicit refusal: treat as disallow-all
                elif status >= 400:
                    rp.parse([])  # no robots.txt: allowed
                else:
                    rp.parse(body.splitlines())
            except NetError:
                rp = None  # cannot confirm policy: be conservative
            self._robots[host] = rp
        rp = self._robots[host]
        return bool(rp and rp.can_fetch(USER_AGENT, url))

    # ---- public ------------------------------------------------------
    def get(self, url: str, *, documented_api: bool = False) -> Response:
        self._check_host(url)
        cached = self.read_cache(url)
        if self.offline:
            if cached is None:
                raise OfflineMiss(f"offline: nothing cached for {url}")
            return Response(url, cached["status"], cached["body"], True)
        if cached and self._wall() - cached["fetched_at"] < self.ttl and cached["status"] < 400:
            return Response(url, cached["status"], cached["body"], True)
        if not documented_api and not self._robots_ok(url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")
        status, body = self._raw(url)
        if status >= 400:
            raise FetchError(f"{url}: HTTP {status}")
        self.write_cache(url, status, body)
        return Response(url, status, body, False)
