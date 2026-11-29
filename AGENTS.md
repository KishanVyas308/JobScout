# AGENTS.md — rules for any AI agent working in this repo

JobScout is a deterministic Python CLI. It works with no agent at all. These rules apply to Claude Code, Codex,
Gemini CLI or anything else that runs or edits it.

## Never
- Auto-apply, send messages or email, submit forms, or contact anyone on the user's behalf. JobScout drafts; the user sends.
- Use anything except public, no-login pages. Never bypass a login, CAPTCHA, paywall or block.
- Scrape Naukri, LinkedIn, Indeed, Foundit, Glassdoor, Wellfound, Instahyre, Cutshort or Internshala. Support them only via
  user-supplied input (pasted text, saved alert emails, a LinkedIn connections CSV, deep-link URLs the user opens themselves).
- Add a dependency, adapter or feature that needs an API key, account, sign-in, token or paid service.
- Contact a host that is not on the allowlist, or edit `net.py` to widen it. Respect robots.txt, rate limits and the honest User-Agent.
- Read or print private files (`profile.yaml`, CGPA, contacts, notes, the database) except to run a task the user asked for, locally.
  Never put them in a commit, an issue, a log, or an outside request.
- Copy data from the private "Job Radar" project or from third-party directories whose terms restrict reuse (e.g. GoodFirms exports).
- Push, publish a package, or create a remote without the user's explicit yes.

## Always
- Change behaviour with tests. Every new source gets a saved fixture in `fixtures/` and a source card in `docs/sources/`.
- Run `pytest` (offline) and `jobscout doctor` before saying something works. Say what is unverified.
- Show evidence for every trust warning ("signs to check"), never a bare verdict, and never block silently:
  every filtered-out lead must carry a reason.
- Keep scoring deterministic. A local model may rephrase an explanation but never sets a score.

## Layout
`src/jobscout/layers/l0..l10` (one module per pipeline layer), `sources/` (adapters), `scheduler/`, `net.py` (the only network code),
`guards.py` (zero-account audit), `packs/` (cities, taxonomy, companies), `fixtures/`, `deploy/`, `docs/`, `site/` (the website).

Skills live in `.claude/skills/<name>/SKILL.md`. They are plain Markdown, so any agent can read them; there is one copy, not two.
