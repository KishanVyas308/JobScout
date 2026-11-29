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


def test_site_and_docs_invite_contributors_and_the_links_exist():
    for needle in ('id="contribute"', "Good first task", "Public pages only", "contributing.md", "/issues"):
        assert needle in SITE, needle
    assert "Contributors welcome" in README and "Come and help" in README
    guide = (ROOT / "docs" / "contributing.md").read_text()
    for heading in ("Start in ten minutes", "Ground rules", "Add a company", "Add a city", "Try it and report back"):
        assert heading in guide, heading
    for path in ("CODE_OF_CONDUCT.md", ".github/ISSUE_TEMPLATE/tried-it.md", ".github/PULL_REQUEST_TEMPLATE.md"):
        assert (ROOT / path).exists(), path
    # every local file the site links to must exist in the repo
    for target in re.findall(r"github\.com/KishanVyas308/JobScout/blob/main/([\w./-]+)", SITE):
        assert (ROOT / target).exists(), target


def test_lime_used_as_text_is_the_readable_shade():
    """Bright lime fails contrast as text on light backgrounds. It may be text only on the dark panels (code, straight talk)."""
    for css, name in ((SITE, "index.html"), ((ROOT / "src/jobscout/dashboard/static/style.css").read_text(), "style.css")):
        for line in css.splitlines():
            if re.search(r"(?<![-\w])color:var\(--(?:lime|limed|accent)\)", line):
                assert ".code" in line or ".talk" in line, f"{name}: {line.strip()[:80]}"
