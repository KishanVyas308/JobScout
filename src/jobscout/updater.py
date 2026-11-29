"""Opt-in updates. OFF by default; JobScout never contacts GitHub for updates unless you turn this on or press a button.

Modes
  off     never contacts anyone about updates (the default)
  notify  checks the latest GitHub release at most once a day and shows a banner; you press Update
  auto    like notify, and also applies a release by itself when ALL of these hold:
            a clean git clone of the official repository, on the main branch, no local edits;
            the release is a tagged release (not a random commit) that fast-forwards your copy;
            it has been public for at least 24 hours (time to pull back a bad release);
            it does not change dependencies (those need `pip install -e .`, so you are told instead).

Safety rules that apply to every update, manual or automatic
  * only the official repository: a fork or any other `origin` is refused;
  * only `git merge --ff-only <release tag>`: never a force-pull or code from a download; going back (`--rollback`) happens only if nothing has changed since the update;
  * an unclean or diverged copy is refused with a plain explanation;
  * the previous commit is remembered so `jobscout update --rollback` can go back;
  * your profile and data live outside the repository and are never touched.
Releases are not cryptographically signed yet; the trust placed in an update is the trust you place in the repository.

The version check is one request to api.github.com through net.Fetcher (allowlisted, honest User-Agent, no key).
Applying an update uses `git fetch`, which contacts github.com. Both are listed by `jobscout doctor`.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import __version__
from .config import iso, parse_iso
from .net import Fetcher, NetError

OWNER, REPO = "KishanVyas308", "JobScout"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
UPDATE_HOSTS = ("api.github.com",)            # version check; `git fetch` additionally talks to github.com when you apply
MODES = ("off", "notify", "auto")
CHECK_EVERY = timedelta(hours=24)
COOLDOWN = timedelta(hours=24)
_OFFICIAL = re.compile(rf"^(https://github\.com/|git@github\.com:|ssh://git@github\.com/){OWNER}/{REPO}(\.git)?/?$", re.I)


class UpdateError(Exception):
    pass


# ------------------------------------------------------------------ small helpers
def parse_version(s: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (s or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


def official_origin(url: str) -> bool:
    return bool(_OFFICIAL.match((url or "").strip()))


def get_meta(conn, key: str, default: str = "") -> str:
    r = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_meta(conn, key: str, value: str) -> None:
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    conn.commit()


def get_mode(conn) -> str:
    m = get_meta(conn, "update_mode", "off")
    return m if m in MODES else "off"


def set_mode(conn, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of: {', '.join(MODES)}")
    set_meta(conn, "update_mode", mode)


# ------------------------------------------------------------------ checking GitHub
@dataclass
class Release:
    tag: str
    url: str
    notes: str
    published_at: str

    def to_json(self) -> str:
        return json.dumps(self.__dict__)


def fetch_latest(fetcher: Fetcher) -> Release:
    """The latest published (non-draft, non-prerelease) GitHub release. Raises UpdateError with a human message."""
    try:
        body = fetcher.get(API_URL, documented_api=True).text
        d = json.loads(body)
    except NetError as e:
        raise UpdateError(f"could not reach GitHub ({e})") from e
    except ValueError as e:
        raise UpdateError("GitHub sent something that is not JSON") from e
    tag = str(d.get("tag_name", ""))
    if parse_version(tag) is None:
        raise UpdateError(f"the latest release has an unexpected tag name ({tag!r}); ignoring it")
    pub = str(d.get("published_at") or "")
    return Release(tag=tag, url=str(d.get("html_url") or f"https://github.com/{OWNER}/{REPO}/releases"),
                   notes=str(d.get("body") or "")[:1500], published_at=pub)


def make_fetcher(home: Path) -> Fetcher:
    return Fetcher(Path(home) / "cache", set(UPDATE_HOSTS), min_interval=1.0, timeout=10, retries=1, cache_ttl_hours=0)


def status(conn) -> dict:
    """What we know right now, with NO network access."""
    latest = None
    raw = get_meta(conn, "update_latest")
    if raw:
        try:
            latest = json.loads(raw)
        except ValueError:
            latest = None
    mode = get_mode(conn)
    newer = bool(latest and is_newer(latest.get("tag", "")))
    return {"mode": mode, "current": __version__, "latest": latest, "newer": newer,
            "last_check": get_meta(conn, "update_last_check") or None, "error": get_meta(conn, "update_error") or None,
            "install": install_kind(), "applied": json.loads(get_meta(conn, "update_applied", "null") or "null")}


def due(conn, now: datetime) -> bool:
    last = get_meta(conn, "update_last_check")
    if not last:
        return True
    try:
        return now - parse_iso(last) >= CHECK_EVERY
    except ValueError:
        return True


def check(conn, home: Path, now: datetime, *, force: bool = False, fetcher: Fetcher | None = None) -> dict:
    """Ask GitHub for the latest release. Without force, only when the mode is not 'off' and a day has passed."""
    if not force and (get_mode(conn) == "off" or not due(conn, now)):
        return status(conn)
    try:
        rel = fetch_latest(fetcher or make_fetcher(home))
        set_meta(conn, "update_latest", rel.to_json())
        set_meta(conn, "update_error", "")
    except UpdateError as e:
        set_meta(conn, "update_error", str(e))
    set_meta(conn, "update_last_check", iso(now))          # also after a failure, so a broken network is not retried every launch
    return status(conn)


# ------------------------------------------------------------------ git
def repo_root() -> Path | None:
    p = Path(__file__).resolve().parents[2]
    return p if (p / ".git").exists() and (p / "pyproject.toml").exists() else None


def install_kind() -> str:
    return "git" if repo_root() else "package"


def _git(repo: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    exe = shutil.which("git")
    if not exe:
        raise UpdateError("git is not installed, so this copy cannot update itself")
    try:
        # no shell, fixed arguments; stdin closed and no terminal, so git can never stop and wait for input
        return subprocess.run([exe, "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, start_new_session=True)
    except subprocess.TimeoutExpired as e:
        raise UpdateError(f"git took too long ({' '.join(args[:2])})") from e


def _out(repo: Path, *args: str) -> str:
    r = _git(repo, *args)
    return r.stdout.strip() if r.returncode == 0 else ""


def _deps(text: str) -> list[str]:
    try:
        return sorted(tomllib.loads(text)["project"]["dependencies"])
    except (KeyError, ValueError):
        return []


def dependencies_change(repo: Path, tag: str) -> bool:
    now = _deps((repo / "pyproject.toml").read_text())
    r = _git(repo, "show", f"{tag}:pyproject.toml")
    return r.returncode == 0 and _deps(r.stdout) != now


def preflight(repo: Path | None, tag: str, *, origin_ok=official_origin) -> str | None:
    """None when it is safe to update to `tag`; otherwise a plain-language reason it is not."""
    if repo is None:
        return ("this copy was not installed from a git clone, so it cannot update itself. "
                f"Reinstall the new version with: pip install --upgrade git+https://github.com/{OWNER}/{REPO}")
    origin = _out(repo, "remote", "get-url", "origin")
    if not origin_ok(origin):
        return f"this clone's origin ({origin or 'none'}) is not the official repository, so it will not be updated automatically"
    branch = _out(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch != "main":
        return f"you are on {branch or 'a detached state'}, not main; switch to main (git switch main) to update"
    if _out(repo, "status", "--porcelain", "--untracked-files=no"):
        return "you have local changes to tracked files; commit or stash them first (git status shows them)"
    if parse_version(tag) is None:
        return f"{tag!r} is not a release tag"
    return None


def apply_update(repo: Path | None, tag: str, *, origin_ok=official_origin) -> dict:
    """Fast-forward this clone to the release tag. Returns {ok, message, previous, current, needs_pip}."""
    reason = preflight(repo, tag, origin_ok=origin_ok)
    if reason:
        return {"ok": False, "message": reason, "needs_pip": False}
    previous = _out(repo, "rev-parse", "HEAD")
    f = _git(repo, "fetch", "--tags", "--quiet", "origin", timeout=120)
    if f.returncode != 0:
        return {"ok": False, "message": f"could not download the update: {(f.stderr or f.stdout).strip()[:200] or 'git fetch failed'}", "needs_pip": False}
    if not _out(repo, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"):
        return {"ok": False, "message": f"release {tag} is not in the repository's tags yet", "needs_pip": False}
    if _git(repo, "merge-base", "--is-ancestor", "HEAD", f"refs/tags/{tag}").returncode != 0:
        return {"ok": False, "message": f"your copy has history that {tag} does not contain, so it cannot be fast-forwarded safely. Nothing was changed.", "needs_pip": False}
    needs_pip = dependencies_change(repo, tag)
    m = _git(repo, "merge", "--ff-only", "--quiet", f"refs/tags/{tag}")
    if m.returncode != 0:
        return {"ok": False, "message": f"the update could not be applied: {(m.stderr or m.stdout).strip()[:200]}", "needs_pip": False}
    return {"ok": True, "previous": previous, "current": _out(repo, "rev-parse", "HEAD"), "needs_pip": needs_pip,
            "message": f"Updated to {tag}." + (" This release changes dependencies: run `pip install -e .` once, then restart." if needs_pip
                                               else " Restart JobScout to use it.")}


def update_now(conn, now: datetime, *, repo: Path | None = None, origin_ok=official_origin) -> dict:
    """Apply the latest release we know about (the caller has checked). Remembers the previous commit for rollback."""
    st = status(conn)
    if not st["newer"]:
        return {"ok": False, "message": f"You already have the latest version ({__version__}).", "needs_pip": False}
    repo = repo if repo is not None else repo_root()
    res = apply_update(repo, st["latest"]["tag"], origin_ok=origin_ok)
    if res["ok"]:
        set_meta(conn, "update_previous", res["previous"])
        set_meta(conn, "update_current", res["current"])
        set_meta(conn, "update_applied", json.dumps({"from": __version__, "to": st["latest"]["tag"], "at": iso(now), "needs_pip": res["needs_pip"]}))
    return res


def auto_update(conn, home: Path, now: datetime, *, repo: Path | None = None, origin_ok=official_origin,
                fetcher: Fetcher | None = None) -> dict:
    """What a timer or the app start does. Honours the mode; never applies unless every safety condition holds."""
    mode = get_mode(conn)
    if mode == "off":
        return {"action": "none", "message": "Updates are off."}
    st = check(conn, home, now, fetcher=fetcher)
    if not st["newer"]:
        return {"action": "none", "message": "Up to date." if not st["error"] else st["error"]}
    tag = st["latest"]["tag"]
    if mode == "notify":
        return {"action": "notified", "message": f"{tag} is available."}
    # auto: every condition, or fall back to telling the user
    published = st["latest"].get("published_at") or ""
    try:
        old_enough = now - parse_iso(published.replace("Z", "+00:00")) >= COOLDOWN
    except ValueError:
        old_enough = False
    if not old_enough:
        return {"action": "waiting", "message": f"{tag} is less than 24 hours old; waiting a day before updating automatically."}
    repo = repo if repo is not None else repo_root()
    reason = preflight(repo, tag, origin_ok=origin_ok)
    if reason:
        return {"action": "blocked", "message": f"{tag} is available but was not applied: {reason}"}
    if repo is not None and (_git(repo, "fetch", "--tags", "--quiet", "origin", timeout=120).returncode != 0 or dependencies_change(repo, tag)):
        return {"action": "blocked", "message": f"{tag} is available, but it changes dependencies (or could not be downloaded), so it was not applied automatically. Run: jobscout update"}
    res = update_now(conn, now, repo=repo, origin_ok=origin_ok)
    return {"action": "applied" if res["ok"] else "blocked", "message": res["message"]}


def rollback(conn, *, repo: Path | None = None, origin_ok=official_origin) -> dict:
    prev = get_meta(conn, "update_previous")
    repo = repo if repo is not None else repo_root()
    if not prev:
        return {"ok": False, "message": "There is no earlier version recorded to go back to."}
    reason = preflight(repo, "v0.0.0", origin_ok=origin_ok)
    if reason:
        return {"ok": False, "message": reason}
    if _out(repo, "rev-parse", "HEAD") != get_meta(conn, "update_current"):
        return {"ok": False, "message": "this copy has changed since the update (new commits or another update), so going back automatically could lose work. Nothing was changed."}
    if _git(repo, "reset", "--hard", "--quiet", prev).returncode != 0:
        return {"ok": False, "message": "could not go back; the recorded version is not in this clone"}
    set_meta(conn, "update_previous", "")
    set_meta(conn, "update_current", "")
    set_meta(conn, "update_latest", "")
    return {"ok": True, "message": "Went back to the previous version. Restart JobScout. (Updates stay on; turn them off if you want to stay here.)"}
