# JobScout

A free, open-source, **local-first** tool that finds, ranks and explains job and internship leads for
software freshers in India (Ahmedabad and other tier-2 cities first, then the big hubs).

It runs on your own PC. It needs **no account, API key, sign-in or paid service**, sends **no telemetry**, and loads **no CDN assets**.
It finds leads, tells you why each one fits, flags risky offers with evidence, remembers what you applied to or skipped,
and reports only what *changed* each day.

> Status: **Phase 4 (v0.4)**. Everything from Phase 3, plus a local feedback loop, skill-gap plans, weekly reports, a pack checker and an optional local-model extra.
> (Phase 3 summary:  Fresher mode and **switcher mode**, local dashboard, paste-to-lead, `.eml`/`.mbox` import, referrals from your own
> LinkedIn CSV, two opt-in remote feeds, server deploy files and the full agent kit work and are tested offline on synthetic data.
> Not yet live-verified against any real company board (see "What is unverified"). Tested offline on synthetic data only.)

## Try it in two minutes (no network)

```bash
git clone https://github.com/KishanVyas308/JobScout && cd JobScout
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

jobscout demo                # synthetic profile + 5 synthetic Gujarat companies, cached locally
jobscout scan --offline      # first scan = baseline
jobscout today               # ranked leads, each with a written score breakdown
jobscout today --show-excluded   # what was filtered out, and why (nothing is dropped silently)

jobscout demo --day 2        # pretend it is the next day
jobscout scan --offline      # only changes: new, edited, closed
jobscout doctor              # every host the tool may contact; none needs credentials
```

Your own data lives in `~/.jobscout` (override with `--home` or `JOBSCOUT_HOME`): `jobscout.db`, `profile.yaml`, `config.yaml`, `cache/`, `digests/`.
These files are private and git-ignored.

## Use it for real

```bash
jobscout init                                   # wizard -> profile.yaml (edit any time)
jobscout company add "Acme" --ats greenhouse --token acme --city Ahmedabad --type product
jobscout company add "Local Soft" --ats careers --careers-url https://example.com/careers --city Surat
jobscout company import my_companies.csv        # name,website,careers_url,ats,ats_token,city,type,priority
jobscout scan                                   # online: polite, cached, robots-aware
jobscout today                                  # new, good-match leads you have not acted on
jobscout apply <id> | save <id> | skip <id> --reason wrong_stack | snooze <id> --days 7
jobscout tracker ; jobscout followups ; jobscout digest
jobscout serve                                  # dashboard at http://127.0.0.1:8765 (localhost only, no CDN, no JavaScript)
pbpaste | jobscout paste                        # any WhatsApp/Telegram/placement-cell text becomes a scored lead (macOS; or --file)
jobscout import-email alert.eml                 # saved alert email or .mbox; links are listed, never opened
jobscout answers set notice_period "Immediate"  # local answers bank
jobscout discover overpass --city Ahmedabad     # IT offices from OpenStreetMap (public, cached, run rarely)
jobscout discover detect                        # find each company's careers page / ATS from its own homepage
jobscout export backup.zip ; jobscout import backup.zip --force
```

Run it daily with the templates in `deploy/` (cron, launchd, systemd timer). If the machine was off, `jobscout today` catches up first.

## Switcher mode (changing companies)

`jobscout init` asks for mode. Switcher mode hides roles below your level (no step down), roles asking far more experience than you have,
stated pay below ~90% of your expected CTC, roles whose joining window is shorter than your notice (unless you can buy it out), and anything from
your **current employer, its clients, or anyone you list** (also when the posting merely mentions them). Scoring reweights toward skill depth 30,
level 20, pay 20, notice 10, city 10, terms 5, freshness 5. Current and expected CTC stay in your local profile.
`jobscout connections <linkedin.csv>` loads your own LinkedIn export; leads then show "you know N people here", and `jobscout referral <id>`
prints a draft ask you review and send yourself. **Discreet mode** writes no digest files and gives the dashboard a neutral title ("Notes").
Try it: `jobscout demo --mode switcher && jobscout scan --offline && jobscout today`.

## Learning from you, closing gaps, weekly report (Phase 4)

* **Feedback loop (L10):** `jobscout skip <id> --reason wrong_stack|wrong_city|service_company|low_pay|bond|other` and your saves/applications nudge later scores.
  It needs 3+ skips of one kind (2+ saves) first, each nudge is a separate, explained line in the breakdown, the total is capped at -10..+8, and it never
  changes a hard filter or the component weights. If your skips contradict your profile (e.g. you keep skipping a city you accept), `jobscout feedback show`
  *suggests* the exact edit; it never applies it. `jobscout feedback reset` forgets everything; `feedback.enabled: false` in `config.yaml` turns it off;
  `jobscout rescore` re-applies after you edit `profile.yaml`.
* **Skill gaps:** `jobscout gaps` ranks the skills your good-fit roles ask for that you do not list, each with a two-week project (week-by-week, a deliverable,
  an interview line) preferring a base you already have. `jobscout projects <id>` maps your own projects to a posting's requirements; each lead also carries a
  **readiness %** (listed skills you really have; "want to grow into" skills do not count). `jobscout resume-check cv.txt` lists keywords your resume lacks;
  it never rewrites it, and it keeps "you claim this" separate from "a gap, add only if true".
* **Weekly report:** `jobscout report` writes Markdown + HTML from your own database: new roles, why others were filtered, where and in what skills your list produced openings,
  stated pay (with how few roles state it), your skips, pipeline, follow-ups, failing companies. It describes *your list*, not the job market.
* **Optional local model (not core):** `jobscout explain <id> --rephrase` asks a model on this computer (Ollama) for a plain-words version of the explanation.
  Loopback-only (any other host is refused), no key, off unless you pass the flag; the score and breakdown are printed from the deterministic code and the model cannot change them.
  The explanation text may include your pay figures, so it is sent only to your own machine.
* **Contributors:** `jobscout pack check` validates packs (also run in CI). See [docs/contributing.md](docs/contributing.md).

## Remote feeds (opt-in)

`jobscout feed enable remotive` or `remoteok`: public feeds, no key, only entries open to India/worldwide, shown "via Remotive/RemoteOK" with the
original link. Remote roles stay hidden unless your profile opts in. Check each site's terms yourself (source cards say they were not re-read).

## Running on a server

See [docs/server.md](docs/server.md): systemd timer with catch-up, backups, one-file export/import. The dashboard stays on localhost; use an SSH
tunnel from other machines. `jobscout set-password` + `serve --host <private IP>` exists for a trusted LAN (plain HTTP; read the warning).

## How it works

`L0 profile → L1 discovery → L2 collection → L3 normalisation → L4 identity → L5 hard filters → L6 scoring → L7 trust → L8 enrichment → L9 action → L10 feedback`
(L8 and L10 are later phases; L1 discovery is partial: your CSV, snowballing from pasted leads and emails, OpenStreetMap, homepage detection). Each layer is its own module; `jobscout layer normalise|filter|score` runs one layer with JSON in and JSON out.

* **India-specific normalisation:** "0-1 yrs", "SDE-2", "Trainee", "GET" → experience range and level; "12-18 LPA", "₹1.2L/month",
  "₹15,00,000 p.a." → annual INR, with **stipend kept separate from CTC**; notice period; batch/degree/percentage/backlog eligibility;
  bond, service-agreement and training clauses; skill aliases ("React.js" = "ReactJS" = "React"); city aliases and multi-city postings
  ("Bengaluru / Pune / Hyderabad"); Gujarat micro-markets (SG Highway, GIFT City, Infocity…).
* **Scoring (fresher mode, deterministic, no model):** skills you can show 25 · fresher-friendliness 20 · city/commute 15 · learning value 15 ·
  pay (neutral if unstated) 10 · terms (no bond, conversion) 10 · freshness 5. Every lead gets a written breakdown, matched skills and gaps.
  Weights are configurable in `config.yaml`.
* **Daily and incremental:** identity by company + posting id (so a pay or city edit is an *edit*, not a new job); states new / edited /
  closed / reopened / reposted; first-seen kept forever. Scheduler with a daily budget (default 150 companies), priority queue
  (watch daily, normal weekly, quiet monthly), per-company timeout, **circuit breaker** (3 failures pauses a company; see `jobscout attention`),
  checkpoint after every company so an interrupted run resumes.
* **Memory rules:** applied job never shown again; applied company hidden 90 days (`days`), only that role (`role`) or forever (`forever`), with a
  strong different role still flagged with a note; skipped leads stay hidden with a reason; shown-but-ignored leads reappear once after 7 days.
* **Trust ("signs to check", never "this is a scam"):** fees, unpaid/certificate-only internships, long bonds, free-email contacts,
  WhatsApp-only, body-shop wording, ghost-job age, walk-in drives. Each sign carries its evidence.

## What it does NOT do

It does not apply for you, send messages or emails, fill forms, log in anywhere, solve CAPTCHAs, or scrape Naukri, LinkedIn, Indeed, Foundit,
Glassdoor, Wellfound, Instahyre, Cutshort or Internshala. It does not tell you a job is a scam or guarantee a posting is real.
It does not use an LLM to score. It does not ship a list of real companies (see below).

## The zero-account rule, enforced in code

* `net.py` is the only network code. Every adapter declares its hosts; any other host (including via redirect) is blocked.
* Requests carry only `User-Agent` and `Accept`. A test fails if adapter or network code reads an environment variable or mentions auth headers/keys.
* `jobscout doctor` prints every host and whether any needs credentials. `scan --offline` opens no socket.
* robots.txt is honoured for careers pages (documented public JSON APIs are used as intended). Per-host rate limit, 20 h cache, bounded retries.

## Crawl policy

One request per company per run, ≥ 1 s between requests to a host, honest User-Agent with a link to this repo, cached responses,
at most 2 retries, a failing company is paused by the circuit breaker rather than hammered. Only add careers pages whose terms allow
automated reads. Public-API adapters need nothing but the company's board name.

## Coverage in small cities starts slowly

There is **no bundled list of real companies**. `packs/companies/gujarat_starter.csv` is deliberately empty until each row is verified
(the company exists, its board/page works, and its terms allow reading it). The tool grows *your* list from your own CSV and the companies you
add; later phases add snowballing from pasted leads and alert emails, and city discovery from OpenStreetMap/Wikidata.
Expect coverage in Ahmedabad, Vadodara or Surat to build up over days and weeks, and to depend on the list you feed it.

## What is unverified (be sceptical)

* **The feedback loop has never been used on real behaviour.** Thresholds (3 skips, caps of -10/+8) are my judgement, not tuned on data; skip reasons are coarse, so it can learn the wrong lesson. That is why every nudge is shown, capped, resettable and the filters are never changed for you.
* **Project ideas are generic and untested by learners;** week plans may be too tight or too loose. They are suggestions, not a curriculum.
* **The Ollama extra has not been run against a real model** (tested with a fake local server response); output quality is whatever your model gives.
* **Readiness and gap numbers inherit the taxonomy's limits:** a skill the taxonomy does not know is invisible to them.

* **Switcher mode has never been used by a real switcher.** Level mapping (SDE-1/2/3, "Associate", "Senior") and the notice/pay rules are tested on synthetic postings; real postings are messier. Level is inferred from the title and years, not from the job description's seniority.
* **The private-network dashboard mode has been tested only with Flask's test client**, not over a real network. It is plain HTTP.

* **The dashboard has been exercised only through Flask's test client and one `curl`, not by a person in a browser.** Layout, mobile view and accessibility are unchecked.
* **Paste and email parsing are heuristics tuned on a few synthetic posts.** Expect misses on real WhatsApp text; the company name is the weakest field (you can supply it with `--company`). An alert digest with unusual formatting falls back to one lead per email.
* **Overpass and homepage detection have never run against the live services**; they are tested on synthetic responses and the cache. OpenStreetMap data is © OpenStreetMap contributors (ODbL); keep that attribution if you share it.

* **Live-verified once (2026-11-29), on one real public board each:** Greenhouse (692 roles), Lever (159), Ashby (22), Remotive (8 kept) and RemoteOK (4 kept) answered and parsed. That run found and fixed 8 defects the synthetic fixtures could not show (dollar pay read as rupees, company home city stamped on foreign roles, response truncation at 5 MB, false bond and remote detection, region-locked remote passing, bare "401k"/"45K" read as pay, "Manager" read as 8+ years). It is **one snapshot, not ongoing monitoring**: boards change, and a different company's postings may expose other parser gaps.
* **Careers pages, tested once on 4 real Ahmedabad software companies (2026-11-29):** homepage detection found a careers page for 3 and honoured one company's robots.txt refusal. Two pages list openings as plain text, which the new text-card extractor reads; one page's openings load via JavaScript, so JobScout sees nothing there (it will not guess). Terms of those sites were not reviewed, and none are shipped in any pack.
* **Still never run live:** Overpass and the Ollama extra. The fresher Today list on real India data is still just a handful of roles from three sites.
* **Fresher fit on real data is unproven:** the live boards had almost no entry-level engineering roles in India, so the fresher Today list was empty on them. The fresher path is exercised only on synthetic data.
* Terms: the documentation pages for the five API sources were read on 2026-11-29 (quoted in the source cards); this is not legal advice. Remotive and RemoteOK require attribution and forbid republishing, so **do not share digests that contain their leads**.
* Greenhouse/Lever/Ashby are common in startups and product firms; **many small Indian companies use none of them**, which is why the careers-page
  adapter exists. Zoho Recruit, Keka, Darwinbox and Workday endpoints are not researched yet.
* The percentage ↔ CGPA conversion (×9.5) is an approximation and is labelled as such.
* Tier-2 city seed data (aliases, micro-markets) is hand-written and incomplete; corrections are welcome.

## Regional presets

Cities are packs in `packs/cities/*.yaml` (Gujarat + a hubs/other-tier-2 file today). Your tiers come from your profile:
home city and its commute cluster are Tier A, accepted cities Tier B, big hubs Tier C (only if you accept relocation).
Packs today: Gujarat, Madhya Pradesh, Rajasthan, Maharashtra (tier-2), South tier-2, and hubs/Delhi-NCR/Kolkata. Aliases and micro-markets are hand-written and incomplete.

## Contributing

See [docs/contributing.md](docs/contributing.md): add a company, a city, or an adapter plus fixture. Agents: read [AGENTS.md](AGENTS.md).

## Roadmap

Phase 2 (done, except as listed below): dashboard, paste-to-lead, `.eml` import, answers bank, discovery. Not yet: HTMX (needs a vendored download; the dashboard uses plain forms), per-lead application pack, Wikidata and startup-news RSS discovery. Phase 3 (done): switcher mode, referrals, remote feeds, more city packs, server docs and the agent kit. Phase 4 (done): feedback loop, skill-gap plans, weekly reports, pack checker, local-model extra. Not built: drive/test calendar, per-lead application pack, Wikidata and news discovery, HTMX. Optional account-based plugins (IMAP, Telegram, ntfy, scheduled Action) only on request.

MIT licensed.
