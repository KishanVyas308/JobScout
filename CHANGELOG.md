# Changelog

## 0.8.0
- **Opt-in updates.** Off by default: JobScout never contacts GitHub about updates on its own. Turn them on in **More, then Updates** (or `jobscout update --mode notify|auto`):
  - **Tell me:** at most one check a day when the app starts, a banner, and an **Update now** button.
  - **Update by itself when safe:** applies a release automatically only if it is the official repository, a tagged release (not a random commit), a fast-forward, a clean copy on `main`, at least a day old, and with no dependency changes. Otherwise it explains why not.
  - **Rollback** (`jobscout update --rollback`), only if nothing changed since the update. `jobscout update --check`, `--status`, `--yes`, and `--auto` (for timers) are available. Your data is never touched. Docs: `docs/updating.md`.
  - `jobscout doctor` lists the two hosts involved. The updater is covered by the zero-credentials audit. 60 new tests use real temporary git repositories; the test suite can never update this checkout.

## 0.7.0
- **Smart setup.** The setup page now starts with a ready-to-copy **prompt for any AI chatbot**. It interviews you (or reads your resume and asks only what is missing) about everything JobScout can use, and returns one JSON profile. Paste that reply (or upload a `.json` file) and JobScout validates every field, tidies common slips ("B.Tech", "Full-Stack", "₹10,000", "Baroda"), explains each problem by field name, and saves nothing until the profile is valid. Also in the terminal: `jobscout profile-prompt` and `jobscout init --from-json FILE` (`--check` to validate only). Docs: `docs/profile-json.md`, generated from the same code as the prompt.
- **White theme only, everywhere.** The app no longer follows the system dark mode; it matches the website.

## 0.6.4
- **New logo.** A scout's magnifier whose lens shows itemised score bars: it says "scout" and "shows its working", and it stays readable as a tiny tab icon (below 48px it switches to a bolder two-bar version). Replaces the plain "J" tile. Used on the website, the 404 page, the app header and tab icon, the README, the web manifest icons and the social-preview image. Vector sources: `site/logo.svg` (full) and `site/favicon.svg` (small sizes).
- The app now has a proper tab icon. In discreet mode it shows no logo and no icon.

## 0.6.3
- **Fixed: `jobscout` crashed with "Address already in use" when port 8765 was taken, and still opened your browser on whatever app owned that port.** Now: if a JobScout is already running there, it opens that one instead of starting a second; if another program has the port, it quietly uses the next free port and tells you; the browser opens only after the server has really started. With an explicit `--port` that is busy, it stops with a clear message and a suggestion. Startup messages show immediately even when output is logged.

## 0.6.2
- **The deployed site is now proper.** Cloudflare was publishing the *whole repository* (source, tests, README) and answering every unknown address, even `/robots.txt` and `/favicon.ico`, with the home page. The website now lives in `site/` (with `wrangler.toml` telling Cloudflare to publish only that folder) and has a real 404 page, `robots.txt`, `sitemap.xml`, favicon set, web manifest, security headers and a 1200x630 social-preview image, so shared links show a proper card.
- Page: scales up on large screens, skip-to-content link, light/dark theme colours, structured data.
- **Repo tidy-up:** removed the duplicate `skills/` folder (the one copy is `.claude/skills/`), the unused `.nojekyll`, my design-tool settings (`.impeccable/`) and two unused helper functions. GitHub About now has a description, website link and topics.

## 0.6.1
- **New look**, taken from a warm, lime-accented editorial style: the website (`index.html`) is redesigned (app-window hero with itemised score, sticker, ticker, "straight talk" card, contribute section, FAQ) and the app uses the same palette.
- **Open to everyone:** a welcoming contributing guide with ten-minute start and task table, a code of conduct, an "I tried it" issue template, and a Contribute section in the README and on the site.
- Contrast fix: lime used as text now uses a darker, readable green.

## 0.6.0
- **The app does everything now.** Plain `jobscout` opens it in your browser: a first-run setup form (or "Try with demo data"), **Add a company by pasting a link** (Greenhouse, Lever and Ashby boards are recognised; anything else becomes a careers page), a **Scan now** button that runs in the background, a Settings page, and an **Add** page for pasted job posts and earlier applications.
- **Record applications you made before using JobScout:** Add page or `jobscout applied "Company" --role "..." --date YYYY-MM-DD`. They are hidden from suggestions and get a follow-up date.
- Redesigned to match the website: four plain tabs (Today, Applied, Add, More), a score receipt on every lead, friendly skip reasons, helpful empty states. Still no JavaScript, no CDN, no inline styles.
- Pasted company links are validated (`javascript:`, `ftp:` and non-domains are refused).

## 0.5.0
- **`jobscout next`**: tells you the next step from where you are (no profile, no companies, first scan, leads waiting, follow-ups due, failing companies).
- Friendlier `--help` with a quick start; shorter usage line.
- New landing page (`index.html`, self-contained, no external files) and a rewritten README built around what a user does.
- Tests keep the README and the page honest: every command they mention must exist, and the page may not load external assets.

## 0.4.2
- Careers pages: a conservative text extractor for openings listed as plain text (anchored to an "Open positions" section and Apply/View cards). Found by running on four real Ahmedabad company pages.
- New `software_only` filter (on by default) hides sales, finance and ops roles, with a visible reason.

## 0.4.1
- First run on real public boards (Greenhouse, Lever, Ashby, Remotive, RemoteOK). Fixed: dollar pay read as rupees, "401k"/"45K" read as pay, a company's home city stamped on roles in other countries, silent truncation of large responses, false bond and remote detection, region-locked remote roles passing for people who opted in to remote, unknown locations passing silently, "Manager" read as 8+ years.
- Source cards record what was verified live and what each source's documentation says.

## 0.4.0
- Feedback loop (L10): bounded, explained, resettable score nudges from skips and saves. Filter changes are suggested, never applied.
- `gaps` (skill gaps with two-week project plans), `projects`, `resume-check`, readiness %, `report` (weekly), `pack check` for contributors, optional local-model rephrase.
- Fixed: "C", "C++" and "C#" collapsed into one skill.

## 0.3.0
- Switcher mode (level, notice period, expected CTC, employer and client block list, discreet mode), referrals from a LinkedIn connections CSV, opt-in Remotive/RemoteOK feeds, more city packs, private-network dashboard with a local password, server docs, the full agent kit.

## 0.2.0
- Local dashboard (no JavaScript, no CDN), paste-to-lead, `.eml`/`.mbox` import, answers bank, discovery (snowballing, OpenStreetMap, homepage ATS detection).

## 0.1.0
- Core engine: profile, India-specific normalisation, hard filters, transparent scoring, trust signs, daily incremental scan (budget, timeout, circuit breaker, resume), memory rules, digest, `doctor`, offline mode.
