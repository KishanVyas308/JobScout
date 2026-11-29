"""The README and the landing page must stay truthful and self-contained."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import jobscout
from jobscout.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text()
SITE = (ROOT / "index.html").read_text()


def subcommands() -> set[str]:
    p = build_parser()
    for a in p._actions:
        if a.__class__.__name__ == "_SubParsersAction":
            return set(a.choices)
    raise AssertionError("no subcommands found")


def code_spans(text: str, html: bool = False) -> str:
    """Only text a user would copy: fenced/inline code in Markdown, or <pre>/<code> in HTML. Prose is ignored."""
    if html:
        parts = re.findall(r"<(?:pre|code)[^>]*>(.*?)</(?:pre|code)>", text, re.S)
        return "\n".join(re.sub(r"<[^>]+>", "", x) for x in parts)
    return "\n".join(re.findall(r"```.*?\n(.*?)```", text, re.S) + re.findall(r"`([^`\n]+)`", text))


def mentioned_commands(text: str) -> set[str]:
    return set(re.findall(r"(?<![\w/.-])jobscout (?:--\S+ \S+ )*([a-z][a-z-]+)", text))


def test_every_command_the_readme_mentions_exists():
    cmds = mentioned_commands(code_spans(README))
    assert {"demo", "scan", "today", "next", "init", "gaps", "report", "doctor"} <= cmds
    assert cmds <= subcommands(), cmds - subcommands()


def test_every_command_the_site_mentions_exists():
    cmds = mentioned_commands(code_spans(SITE, html=True))
    assert {"demo", "scan", "today", "next"} <= cmds
    assert cmds <= subcommands(), cmds - subcommands()


def test_site_is_self_contained_and_accessible():
    assert not re.search(r'<script[^>]+src=', SITE) and not re.search(r'<link[^>]+rel=["\']stylesheet', SITE)
    assert not re.search(r"@import|url\(\s*['\"]?https?:", SITE)
    external = set(re.findall(r'(?:href|src)=["\'](https?://[^"\']+)', SITE))
    assert external and all(u.startswith("https://github.com/KishanVyas308/JobScout") for u in external), external
    for needle in ('<html lang="en">', "<title>", 'name="description"', 'name="viewport"', "prefers-reduced-motion", ":focus-visible",
                   'role="tablist"', "prefers-color-scheme"):
        assert needle in SITE, needle
    for target in re.findall(r'data-copy="(#[\w-]+)"', SITE):
        assert f'id="{target[1:]}"' in SITE


def test_site_numbers_match_the_real_demo():
    """The receipt on the page must add up, because that is the whole claim of the product."""
    rows = re.findall(r'class="pts">([\d.]+) / ([\d.]+)</td>', SITE)
    assert len(rows) == 7 and sum(float(w) for _, w in rows) == 100
    assert round(sum(float(p) for p, _ in rows)) == int(re.search(r"<tfoot><tr><td>Score</td><td>(\d+)</td>", SITE).group(1)) == 91


def test_versions_agree():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert meta["project"]["version"] == jobscout.__version__
    assert f"Version {'.'.join(jobscout.__version__.split('.')[:2])}" in README
    assert f"## {jobscout.__version__}" in (ROOT / "CHANGELOG.md").read_text()
    assert (ROOT / ".nojekyll").exists()


def test_readme_status_table_does_not_overclaim():
    for honest in ("Never run live", "Not tested by me", "Thin."):
        assert honest in README
