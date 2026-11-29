"""The README and the landing page must stay truthful and self-contained."""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import jobscout
from jobscout.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text()
SITE_URL = "https://jobscout-9jk.pages.dev"
SITE_DIR = ROOT / "site"
SITE = (SITE_DIR / "index.html").read_text()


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
    allowed = ("https://github.com/KishanVyas308/JobScout", SITE_URL)
    assert external and all(u.startswith(allowed) for u in external), external
    for needle in ('<html lang="en">', "<title>", 'name="description"', 'name="viewport"', "prefers-reduced-motion", ":focus-visible",
                   'role="tablist"'):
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
    """Bright lime fails contrast as text on light backgrounds."""
    for css, name in ((SITE, "site/index.html"), ((ROOT / "src/jobscout/dashboard/static/style.css").read_text(), "style.css")):
        for line in css.splitlines():
            if re.search(r"(?<![-\w])color:var\(--(?:lime|limed|accent)\)", line):
                assert name == "style.css" and (".code" in line or ".talk" in line), f"{name}: {line.strip()[:80]}"


def test_public_pages_use_only_the_white_theme():
    for page in (SITE, (SITE_DIR / "404.html").read_text()):
        assert '<meta name="color-scheme" content="only light">' in page
        assert '<meta name="theme-color" content="#FFFFFF">' in page
        assert "color-scheme:only light" in page
        assert "--paper:#FFFFFF" in page
        assert "prefers-color-scheme" not in page

    manifest = json.loads((SITE_DIR / "site.webmanifest").read_text())
    assert manifest["background_color"] == manifest["theme_color"] == "#FFFFFF"


# ---------------------------------------------------------------- the deployed site
def test_cloudflare_publishes_only_the_site_folder():
    cfg = tomllib.loads((ROOT / "wrangler.toml").read_text())
    assert cfg["pages_build_output_dir"] == "./site" and cfg["name"]
    assert not (ROOT / "index.html").exists(), "a root index.html would make a static host publish the whole repository"


def test_site_folder_has_everything_a_real_site_needs():
    for name in ("index.html", "404.html", "robots.txt", "sitemap.xml", "favicon.svg", "favicon.ico", "apple-touch-icon.png",
                 "og.png", "icon-192.png", "icon-512.png", "site.webmanifest", "_headers"):
        assert (SITE_DIR / name).exists(), name
    assert "Sitemap: " + SITE_URL in (SITE_DIR / "robots.txt").read_text()
    assert SITE_URL + "/" in (SITE_DIR / "sitemap.xml").read_text()
    assert "noindex" in (SITE_DIR / "404.html").read_text()


def test_social_preview_is_a_real_1200x630_png_and_the_page_points_at_it():
    png = (SITE_DIR / "og.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    assert (w, h) == (1200, 630) and len(png) < 600_000
    for needle in (f'og:image" content="{SITE_URL}/og.png"', 'name="twitter:card" content="summary_large_image"', f'rel="canonical" href="{SITE_URL}/"',
                   'rel="apple-touch-icon"', 'rel="manifest"', "og:image:alt"):
        assert needle in SITE, needle


def test_page_has_a_skip_link_and_structured_data():
    assert 'class="skip" href="#main"' in SITE and 'id="main"' in SITE
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', SITE, re.S).group(1))
    assert ld["@type"] == "SoftwareApplication" and ld["offers"]["price"] == "0" and ld["codeRepository"].endswith("/JobScout")


def test_security_headers_file_is_valid_and_strict():
    h = (SITE_DIR / "_headers").read_text()
    for needle in ("X-Content-Type-Options: nosniff", "X-Frame-Options: DENY", "frame-ancestors 'none'", "form-action 'none'", "default-src 'self'"):
        assert needle in h, needle


def test_repo_has_one_copy_of_each_skill_and_no_tool_noise():
    assert not (ROOT / "skills").exists(), "skills live only in .claude/skills"
    import subprocess
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert not [t for t in tracked if t.startswith((".impeccable/", "skills/")) or t == ".nojekyll"]
    for f in (ROOT / ".claude" / "agents").glob("*.md"):
        for ref in re.findall(r"(?:\.claude/)?skills/[\w-]+(?:\.md|/SKILL\.md)", f.read_text()):
            assert ref.startswith(".claude/skills/") and (ROOT / ref).exists(), (f.name, ref)


# ---------------------------------------------------------------- the logo
def _svg_body(path):
    import xml.dom.minidom
    text = path.read_text()
    xml.dom.minidom.parseString(text)                      # must be valid XML
    return text[text.index(">") + 1: text.rindex("</svg>")]


def test_logo_files_are_valid_svg_in_the_brand_colours():
    for name in ("logo.svg", "favicon.svg"):
        body = (SITE_DIR / name).read_text()
        assert "#D8F25A" in body and "#1D1E1A" in body and "viewBox=\"0 0 64 64\"" in body, name
    assert "aria-label=\"JobScout logo\"" in (SITE_DIR / "logo.svg").read_text()
    # three score bars at full size, two bolder ones for tiny sizes
    assert (SITE_DIR / "logo.svg").read_text().count("<rect") == 4 and (SITE_DIR / "favicon.svg").read_text().count("<rect") == 3


def test_one_logo_everywhere_the_inline_copies_match_the_source_file():
    small = _svg_body(SITE_DIR / "favicon.svg")
    assert small in SITE, "website header logo drifted from site/favicon.svg"
    assert small in (SITE_DIR / "404.html").read_text()
    app = ROOT / "src" / "jobscout" / "dashboard"
    assert small in (app / "templates" / "base.html").read_text()
    assert (app / "static" / "favicon.svg").read_text() == (SITE_DIR / "favicon.svg").read_text()
    assert "site/logo.svg" in README


def test_raster_icons_are_the_right_sizes():
    def size(path):
        b = path.read_bytes()
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    assert size(SITE_DIR / "icon-512.png") == (512, 512) and size(SITE_DIR / "icon-192.png") == (192, 192)
    assert size(SITE_DIR / "apple-touch-icon.png") == (180, 180)
    ico = (SITE_DIR / "favicon.ico").read_bytes()
    count = int.from_bytes(ico[4:6], "little")
    sizes = {ico[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 32, 48} <= sizes


def test_app_shows_the_logo_and_tab_icon_but_not_in_discreet_mode(tmp_path):
    from conftest import T0
    from jobscout.cli import main
    from jobscout.dashboard.app import create_app
    h = tmp_path / "h"
    main(["--home", str(h), "demo"]); main(["--home", str(h), "scan", "--offline"])
    c = create_app(h, now_fn=lambda: T0).test_client()
    page = c.get("/").get_data(as_text=True)
    assert 'class="logo"' in page and 'rel="icon"' in page and c.get("/static/favicon.svg").status_code == 200
    sw = tmp_path / "s"
    main(["--home", str(sw), "demo", "--mode", "switcher"])
    prof = sw / "profile.yaml"
    prof.write_text(prof.read_text().replace("discreet: false", "discreet: true"))
    neutral = create_app(sw, now_fn=lambda: T0).test_client().get("/").get_data(as_text=True)
    assert 'class="logo"' not in neutral and 'rel="icon"' not in neutral and "<svg" not in neutral
