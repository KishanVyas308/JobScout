"""The zero-account rule and the network allowlist, enforced by tests (no real network is ever used)."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from jobscout import guards
from jobscout.cli import main
from jobscout.net import (FetchError, Fetcher, HostNotAllowed, OfflineMiss, RobotsDisallowed, USER_AGENT)
from jobscout.sources import ADAPTERS


class FakeResp:
    def __init__(self, body, status=200):
        self.status, self._b = status, body.encode()

    def read(self, n=-1):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        v = self.routes.get(req.full_url)
        if isinstance(v, Exception):
            raise v
        if v is None:
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b""))
        return FakeResp(v)


def mk(tmp_path, routes, hosts=("boards-api.greenhouse.io", "example.org"), **kw):
    op = FakeOpener(routes)
    f = Fetcher(tmp_path / "c", set(hosts), opener=op, min_interval=0, sleep=lambda s: None, **kw)
    return f, op


# ---------------------------------------------------------------- zero-account rule
def test_no_adapter_or_network_code_reads_keys_or_sends_auth():
    assert guards.audit_sources() == []


def test_audit_would_catch_a_violation(tmp_path, monkeypatch):
    bad = tmp_path / "evil.py"
    bad.write_text('import os\nKEY = os.environ["API_KEY"]\nh = {"Authorization": "Bearer x"}\n')
    monkeypatch.setattr(guards, "audited_files", lambda: [bad])
    assert len(guards.audit_sources()) >= 2


def test_requests_carry_only_ua_and_accept(tmp_path):
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    f, op = mk(tmp_path, {url: "{}"})
    f.get(url, documented_api=True)
    hdrs = {k.lower() for k in op.calls[0].headers}
    assert hdrs <= {"user-agent", "accept"}
    assert op.calls[0].get_header("User-agent") == USER_AGENT
    assert "honours robots.txt" in USER_AGENT


def test_every_adapter_declares_hosts_and_none_need_credentials():
    for name, ad in ADAPTERS.items():
        assert ad.hosts or ad.dynamic_hosts, name
        assert getattr(ad, "needs_credentials", False) is False


def test_doctor_lists_hosts_and_exits_clean(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "--json", "doctor"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["any_host_needs_credentials"] is False
    assert rep["adapters"]["greenhouse"]["hosts"] == ["boards-api.greenhouse.io"]
    assert all(a["needs_credentials"] is False for a in rep["adapters"].values())


# ---------------------------------------------------------------- allowlist
def test_non_allowlisted_host_is_blocked_before_any_request(tmp_path):
    f, op = mk(tmp_path, {})
    with pytest.raises(HostNotAllowed):
        f.get("https://evil.example.net/jobs")
    assert op.calls == []


def test_non_http_scheme_blocked(tmp_path):
    f, _ = mk(tmp_path, {})
    with pytest.raises(HostNotAllowed):
        f.get("file:///etc/passwd")


def test_redirect_to_other_host_is_blocked():
    import urllib.request
    from jobscout.net import _AllowlistRedirect
    h = _AllowlistRedirect({"example.org"})
    req = urllib.request.Request("https://example.org/a")
    with pytest.raises(HostNotAllowed):
        h.redirect_request(req, None, 302, "Found", {}, "https://evil.example.net/x")


# ---------------------------------------------------------------- robots, cache, retries, offline
def test_robots_disallow_is_honoured(tmp_path):
    f, op = mk(tmp_path, {"https://example.org/robots.txt": "User-agent: *\nDisallow: /careers",
                          "https://example.org/careers": "page"})
    with pytest.raises(RobotsDisallowed):
        f.get("https://example.org/careers")
    assert all(c.full_url.endswith("robots.txt") for c in op.calls)


def test_robots_allow_and_missing_robots_allow(tmp_path):
    f, _ = mk(tmp_path, {"https://example.org/robots.txt": "User-agent: *\nDisallow: /private",
                         "https://example.org/jobs": "ok"})
    assert f.get("https://example.org/jobs").text == "ok"
    f2, _ = mk(tmp_path / "b", {"https://example.org/jobs": "ok"})      # robots.txt -> 404 => allowed
    assert f2.get("https://example.org/jobs").text == "ok"


def test_documented_api_skips_robots(tmp_path):
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    f, op = mk(tmp_path, {url: "{}"})
    f.get(url, documented_api=True)
    assert [c.full_url for c in op.calls] == [url]


def test_oversized_response_is_refused_not_truncated_or_cached(tmp_path, monkeypatch):
    import jobscout.net as net
    monkeypatch.setattr(net, "MAX_BYTES", 100)

    class Big(FakeResp):
        def read(self, n=-1):
            return self._b[:n] if n and n > 0 else self._b

    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    op = lambda req, timeout=None: Big("x" * 500)
    f = Fetcher(tmp_path / "c", {"boards-api.greenhouse.io"}, opener=op, min_interval=0, sleep=lambda s: None)
    with pytest.raises(FetchError, match="truncated"):
        f.get(url, documented_api=True)
    assert f.read_cache(url) is None                      # a partial body must never be cached


def test_response_is_cached(tmp_path):
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    f, op = mk(tmp_path, {url: '{"a":1}'})
    assert not f.get(url, documented_api=True).from_cache
    assert f.get(url, documented_api=True).from_cache
    assert len(op.calls) == 1


def test_bounded_retries_then_fetch_error(tmp_path):
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    f, op = mk(tmp_path, {url: urllib.error.URLError("down")}, retries=2)
    with pytest.raises(FetchError):
        f.get(url, documented_api=True)
    assert len(op.calls) == 3          # 1 try + 2 retries, no more


def test_offline_never_opens_a_socket(tmp_path):
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    op = FakeOpener({})
    f = Fetcher(tmp_path / "c", {"boards-api.greenhouse.io"}, offline=True, opener=op, min_interval=0)
    with pytest.raises(OfflineMiss):
        f.get(url)
    f.write_cache(url, 200, "{}")
    assert f.get(url).from_cache and op.calls == []


def test_rate_limit_sleeps_between_requests(tmp_path):
    sleeps = []
    t = [0.0]
    op = FakeOpener({"https://example.org/a": "1", "https://example.org/b": "2", "https://example.org/robots.txt": ""})
    f = Fetcher(tmp_path / "c", {"example.org"}, opener=op, min_interval=1.0, sleep=sleeps.append, monotonic=lambda: t[0])
    f.get("https://example.org/a", documented_api=True)
    f.get("https://example.org/b", documented_api=True)
    assert sleeps and sleeps[0] == pytest.approx(1.0)
