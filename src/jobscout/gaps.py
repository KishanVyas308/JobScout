"""Skill gaps, two-week project plans, project-to-job mapping and the resume-keyword check.

Deterministic and local. The resume check only SHOWS keywords; it never rewrites your resume, and it separates
"you already claim this" from "postings want this, but your profile does not show it" (do not add what is not true).
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict

import yaml

from .config import data_dir
from .layers import l9_action
from .packs import Taxonomy


def _catalogue() -> dict:
    return yaml.safe_load((data_dir() / "packs" / "taxonomy" / "project_ideas.yaml").read_text())["projects"]


def _have(profile: dict) -> set[str]:
    return {s["name"] for s in profile.get("skills", [])} | set((profile.get("switcher") or {}).get("skills_depth", {}))


def good_leads(conn: sqlite3.Connection, cfg: dict) -> list[sqlite3.Row]:
    """Open, passing leads you have not skipped or applied to: the roles you would actually pursue."""
    return conn.execute(
        "SELECT j.*, e.score AS score, e.breakdown AS breakdown FROM jobs j JOIN evaluations e USING(fingerprint) "
        "WHERE j.status='open' AND e.passed=1 AND e.score>=? "
        "AND j.fingerprint NOT IN (SELECT fingerprint FROM actions WHERE kind='skip') "
        "AND j.fingerprint NOT IN (SELECT fingerprint FROM applications) ORDER BY e.score DESC",
        (cfg["scoring"]["min_score"],)).fetchall()


def gap_report(conn: sqlite3.Connection, profile: dict, cfg: dict, top: int = 5) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"leads": 0, "weight": 0.0, "examples": []})
    leads = good_leads(conn, cfg)
    for r in leads:
        for s in json.loads(r["breakdown"])["gaps"]:
            a = agg[s]
            a["leads"] += 1
            a["weight"] += r["score"] / 100
            if len(a["examples"]) < 3:
                a["examples"].append(f"{r['title']} — {json.loads(r['data'])['company']}")
    ranked = sorted(agg.items(), key=lambda kv: (-kv[1]["weight"], kv[0]))[:top]
    return {"leads_considered": len(leads),
            "gaps": [{"skill": k, "leads": v["leads"], "weight": round(v["weight"], 2), "examples": v["examples"],
                      "plan": plan_for(k, profile)} for k, v in ranked]}


def plan_for(skill: str, profile: dict) -> dict | None:
    p = _catalogue().get(skill)
    if not p:
        return None
    have = _have(profile)
    base = [b for b in p.get("builds_on", []) if b in have]
    return {"title": p["title"], "builds_on_what_you_have": base,
            "week1": p["week1"], "week2": p["week2"], "deliverable": p["deliverable"], "interview_line": p["interview_line"],
            "note": ("Builds on " + ", ".join(base) + " which you already list.") if base
            else "Starts from the basics; none of its usual starting skills are in your profile yet."}


def project_map(norm: dict, profile: dict) -> dict:
    """Which of your projects supports which requirement in a posting (from the skills you tagged on each project)."""
    tax = Taxonomy.load()
    projects = profile.get("projects") or []
    owned = {tax.canon(s): p["name"] for p in projects for s in (p.get("skills") or [])}
    covered, uncovered = {}, []
    for s in norm["skills"]:
        names = sorted({p["name"] for p in projects if s in {tax.canon(x) for x in (p.get("skills") or [])}})
        if names:
            covered[s] = names
        else:
            uncovered.append(s)
    return {"covered_by_projects": covered, "not_shown_in_any_project": uncovered, "_owned": len(owned)}


def resume_check(text: str, conn: sqlite3.Connection, profile: dict, cfg: dict, top: int = 15) -> dict:
    """Compare resume keywords with your profile and with the roles you would pursue. Shows; never rewrites."""
    tax = Taxonomy.load()
    in_resume = set(tax.extract(text))
    have = _have(profile)
    wanted: dict[str, int] = defaultdict(int)
    for r in good_leads(conn, cfg)[:top * 2]:
        for s in json.loads(r["data"])["skills"]:
            wanted[s] += 1
    claimed_but_missing = sorted(have - in_resume)
    demanded_have_missing = sorted((s for s in wanted if s in have and s not in in_resume), key=lambda s: -wanted[s])
    demanded_not_have = sorted((s for s in wanted if s not in have), key=lambda s: -wanted[s])
    return {
        "in_resume": sorted(in_resume),
        "you_list_these_in_your_profile_but_the_resume_does_not_mention_them": claimed_but_missing,
        "wanted_by_your_leads_and_in_your_profile_but_missing_from_resume": demanded_have_missing,
        "wanted_by_your_leads_but_not_in_your_profile": demanded_not_have[:top],
        "note": "Add a keyword only if it is true and you can discuss it. The last list is a skill-gap list, not a to-add list.",
        "resume_words": len(re.findall(r"\w+", text)),
    }
