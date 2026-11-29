"""Things the browser UI and the CLI both do, so neither needs the other.

Nothing here contacts anyone except `ScanManager` (which runs the same polite, allowlisted scan as `jobscout scan`).
"""
from __future__ import annotations

import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import demo as demo_mod, paste
from .config import iso, load_config, parse_iso, utcnow
from .db import connect
from .layers import l0_profile, l9_action
from .net import Fetcher
from .packs import CityDB
from .scheduler import runner

SKIP_LABELS = {"wrong_city": "Wrong city", "service_company": "Service company", "low_pay": "Pay too low",
               "wrong_stack": "Wrong tech", "bond": "Has a bond", "other": "Something else"}


# ------------------------------------------------------------------ companies from a link
def company_from_link(url: str, name: str = "", city: str = "") -> dict:
    """One pasted link -> a company row. Known job boards are recognised; anything else is a careers page."""
    url = (url or "").strip()
    bad = ValueError("that does not look like a web link (try https://company.com/careers)")
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url) and not url.lower().startswith(("http://", "https://")):
        raise bad                                  # javascript:, ftp:, file:, mailto: and friends
    u = urlparse(url if "://" in url else "https://" + url)
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", (u.hostname or "")):
        raise bad
    host, parts = u.hostname.lower(), [p for p in u.path.split("/") if p]
    row = {"name": name.strip(), "website": "", "careers_url": "", "ats": "", "ats_token": "", "city": city.strip(),
           "type": "unknown", "priority": "normal"}
    token = parts[0] if parts else ""
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io") and token and token != "embed":
        row.update(ats="greenhouse", ats_token=token)
    elif host == "jobs.lever.co" and token:
        row.update(ats="lever", ats_token=token)
    elif host == "jobs.ashbyhq.com" and token:
        row.update(ats="ashby", ats_token=token)
    else:
        row.update(ats="careers", careers_url=f"{u.scheme}://{u.netloc}{u.path or '/'}" + (f"?{u.query}" if u.query else ""),
                   website=f"{u.scheme}://{u.netloc}/")
    if not row["name"]:
        base = row["ats_token"] or re.sub(r"^(www|careers|jobs)\.", "", host).split(".")[0]
        row["name"] = base.replace("-", " ").replace("_", " ").title()
    row["_kind"] = {"greenhouse": "Greenhouse job board", "lever": "Lever job board", "ashby": "Ashby job board",
                    "careers": "careers page"}[row["ats"]]
    return row


# ------------------------------------------------------------------ applications made before using JobScout
def record_past_application(conn, cfg: dict, company: str, role: str, now: datetime, when: datetime | None = None) -> dict:
    company, role = company.strip(), role.strip()
    if not company or not role:
        raise ValueError("please give both the company and the role")
    r = paste.add_lead(conn, f"{role}\nCompany: {company}", now, company_hint=company, source="manual")
    out = l9_action.set_status(conn, r["fingerprint"], "applied", now, cfg, applied_at=when)
    return {"id": r["id"], "company": company, "role": role, "followup_at": out["followup_at"]}


# ------------------------------------------------------------------ profile form -> profile dict
def _split(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,\n]", s or "") if x.strip()]


def _num(s, cast=int):
    s = (s or "").strip().replace(",", "")
    if not s:
        return None
    try:
        return cast(s)
    except ValueError:
        raise ValueError(f"{s!r} is not a number")


def profile_from_form(form, existing: dict | None = None) -> dict:
    from .packs import Taxonomy
    tax = Taxonomy.load()
    p = l0_profile.normalise_profile(existing or {})
    p["mode"] = "switcher" if form.get("mode") == "switcher" else "fresher"
    ed = p["education"]
    ed["degree"] = form.get("degree") or ed["degree"]
    ed["stream"] = (form.get("stream") or "").strip()
    ed["graduation_year"] = _num(form.get("graduation_year"))
    ed["cgpa"] = _num(form.get("cgpa"), float)
    ed["backlogs"] = _num(form.get("backlogs")) or 0
    p["experience"]["internship_months"] = _num(form.get("internship_months")) or 0
    p["experience"]["work_months"] = _num(form.get("work_months")) or 0
    p["targets"]["role_families"] = form.getlist("role_families") if hasattr(form, "getlist") else form.get("role_families", [])
    skills = []
    for item in _split(form.get("skills")):
        name, _, lvl = item.partition(":")
        lvl = lvl.strip().lower()
        skills.append({"name": tax.canon(name), "level": lvl if lvl in l0_profile.SKILL_LEVELS else "comfortable"})
    p["skills"] = skills
    p["grow_into"] = [tax.canon(x) for x in _split(form.get("grow_into"))]
    p["github"] = (form.get("github") or "").strip()
    loc = p["location"]
    loc["home_city"] = (form.get("home_city") or "").strip()
    loc["accepted_cities"] = _split(form.get("accepted_cities"))
    loc["include_hubs"] = bool(form.get("include_hubs"))
    p["relocation"]["willing"] = bool(form.get("relocate"))
    p["pay"]["min_stipend_monthly"] = _num(form.get("min_stipend_monthly"))
    p["pay"]["min_ctc_annual"] = _num(form.get("min_ctc_annual"))
    p["pay"]["learning_over_pay"] = bool(form.get("learning_over_pay"))
    p["bond"]["max_months"] = _num(form.get("bond_months")) or 0
    p["company_types"] = form.getlist("company_types") if hasattr(form, "getlist") else []
    p["deal_breakers"] = form.getlist("deal_breakers") if hasattr(form, "getlist") else []
    p["remote"]["opt_in"] = bool(form.get("remote_opt_in"))
    p["blocklist"] = _split(form.get("blocklist"))
    sw = p["switcher"]
    sw["years_experience"] = _num(form.get("years_experience"), float) or 0
    sw["level"] = form.get("level") or sw["level"]
    sw["expected_ctc_annual"] = _num(form.get("expected_ctc_annual"))
    sw["notice_days"] = _num(form.get("notice_days")) if (form.get("notice_days") or "").strip() else sw["notice_days"]
    sw["buyout_possible"] = bool(form.get("buyout_possible"))
    sw["current_employer"] = (form.get("current_employer") or "").strip()
    sw["employer_blocklist"] = _split(form.get("employer_blocklist"))
    sw["discreet"] = bool(form.get("discreet"))
    depth = {}
    for item in _split(form.get("skills_depth")):
        n, _, d = item.partition(":")
        try:
            depth[tax.canon(n)] = max(1, min(5, int(d)))
        except ValueError:
            depth[tax.canon(n)] = 3
    if p["mode"] == "switcher" and depth:
        sw["skills_depth"] = depth
        p["skills"] = [{"name": k, "level": "project" if v >= 4 else "comfortable"} for k, v in depth.items()]
    p = l0_profile.normalise_profile(p)
    errs = l0_profile.validate(p)
    if errs:
        raise ValueError(" ".join(errs))
    return p


# ------------------------------------------------------------------ demo
def load_demo(home: Path, mode: str = "fresher") -> dict:
    """Install the made-up profile and companies and scan them offline. No network."""
    from .cli import upsert_company
    conn = connect(Path(home) / "jobscout.db")
    cfg = load_config(Path(home))
    demo_mod.install_profile(Path(home), force=True, mode=mode)
    for c in demo_mod.demo_companies():
        upsert_company(conn, c, "demo")
    demo_mod.prime_cache(Path(home) / "cache", day=1)
    profile = l0_profile.load_profile(Path(home) / "profile.yaml")
    f = Fetcher(Path(home) / "cache", runner.allowed_hosts(conn, cfg), offline=True, min_interval=0)
    s = runner.run_scan(conn, cfg, profile, f, utcnow(), offline=True, resume=False)
    conn.close()
    return {"summary": s.text, "new": s.new}


# ------------------------------------------------------------------ Scan now (background, one at a time)
class ScanManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state: dict = {"running": False, "summary": None, "failures": [], "error": None, "started": None, "offline": False}

    def start(self, home: Path, now_fn=utcnow) -> bool:
        with self._lock:
            if self.state["running"]:
                return False
            self.state = {"running": True, "summary": None, "failures": [], "error": None, "started": iso(now_fn()), "offline": False}
        threading.Thread(target=self._run, args=(Path(home), now_fn), daemon=True).start()
        return True

    def _run(self, home: Path, now_fn) -> None:
        conn = None
        try:
            conn = connect(home / "jobscout.db")
            cfg = load_config(home)
            profile = l0_profile.load_profile(home / "profile.yaml")
            real = conn.execute("SELECT 1 FROM companies WHERE ats!='' AND added_via!='demo'").fetchone() is not None
            offline = not real                      # demo-only data never goes online
            n = cfg["network"]
            f = Fetcher(home / "cache", runner.allowed_hosts(conn, cfg), offline=offline, min_interval=n["min_interval_s"],
                        timeout=n["timeout_s"], retries=n["retries"], cache_ttl_hours=n["cache_ttl_hours"])
            s = runner.run_scan(conn, cfg, profile, f, now_fn(), offline=offline)
            self.state.update(summary=s.text, failures=s.failures, offline=offline)
        except Exception as e:                       # shown in the UI; never crashes the server
            self.state["error"] = f"{type(e).__name__}: {e}"
        finally:
            self.state["running"] = False
            if conn:
                conn.close()
