<p align="center"><img src="site/logo.svg" width="84" height="84" alt="JobScout logo"></p>
<h1 align="center">JobScout</h1>
<p align="center"><b>Job leads that show their working.</b></p>
<p align="center">
A free job finder that runs on <i>your</i> computer. It ranks openings for software freshers in Ahmedabad and across India,<br>
explains every score, warns you about risky offers, and remembers what you have already dealt with.
</p>
<p align="center"><sub>No account · No API key · No tracking · Nothing leaves your PC · MIT licence · <b>Contributors welcome</b></sub></p>

---

```
Associate Software Engineer (Python)  ·  Nimbus Demo Systems, Ahmedabad   (demo data)
  fresher fit   20.0 / 20   open to freshers, 0-1 yrs
  skills        17.9 / 25   4 of 5 listed skills match
  city          15.0 / 15   Ahmedabad, your home city
  learning      15.0 / 15   mentoring, grows your Docker and AWS
  pay           10.0 / 10   stipend up to ₹20,000 a month
  terms         10.0 / 10   no bond, full-time offer possible
  freshness      3.5 /  5   posted 10 days ago
  ───────────────────────
  score           91        gap: REST API     signs to check: none
```

Every lead gets a receipt like this. If something is filtered out, you can see **why**. Nothing is hidden silently.

## Why it exists

- **Job sites bury you** and never say why a job fits. JobScout shows the arithmetic.
- **Tier-2 cities get ignored.** Ahmedabad, Vadodara, Surat, Indore, Jaipur and more are first-class here, with home-city-first ranking.
- **Fake "internships" cost money.** Fees, long bonds, WhatsApp-only offers and certificate-only roles are flagged as *signs to check*, with the evidence.
- **Your data is yours.** Your CGPA, pay expectations and applications live in a folder on your own machine.

## See it in 60 seconds

Needs Python 3.11+ (macOS, Linux; see the Windows note below). **Prefer clicking to typing? After installing, run `jobscout` on its own.** It opens the app in your browser: set up, add companies by pasting a link, scan, and apply, all with buttons.

```bash
git clone https://github.com/KishanVyas308/JobScout && cd JobScout
python3 -m venv .venv && . .venv/bin/activate
pip install -e .

jobscout                    # opens the app. Press "Try with demo data" to look around (no network)
```

Or stay in the terminal:

```bash
jobscout demo               # made-up profile and companies, no network
jobscout scan --offline     # first scan = the baseline
jobscout today              # ranked leads, each with a written score
jobscout today --show-excluded    # what was filtered out, and why
```

Lost at any point? Run **`jobscout next`**. It looks at where you are and tells you the next step.

> **Windows:** activate with `.venv\Scripts\activate`, and use `Get-Clipboard | jobscout paste` for pasting. JobScout is developed and tested on macOS; I have not run it on Windows or Linux myself, so tell me what breaks.

## Set it up for real (about 10 minutes)

> **Everything below can be done in the app.** Run `jobscout`; the first screen is the setup form, **Add** takes a pasted link, and **Scan now** is in the top corner. The commands are for people who like a terminal.

**1. Tell it about you.** The fastest way: let an AI do the typing. Open the app's setup page (`jobscout`), copy the prompt at the top, give it to ChatGPT, Claude or Gemini with your resume, answer its questions, and paste the JSON it returns. JobScout checks every field, fixes common spelling slips and tells you exactly what to correct; nothing is saved until it is valid. In a terminal: `jobscout profile-prompt | pbcopy`, then `jobscout init --from-json profile.json`. Details and the full field list: [docs/profile-json.md](docs/profile-json.md). Or fill in the form yourself; either way it takes about 3 minutes.

Manual alternative, in the terminal: the answers stay in `~/.jobscout/profile.yaml`, which you can edit any time.
```bash
jobscout init
```
Fresher mode asks for degree, batch year, CGPA, skills, home city, accepted cities, pay floor and bond limit. Switcher mode asks for years, level, notice period, expected CTC and who to block.

**2. Tell it which companies to watch.** Pick any of these:
```bash
# a company with a Greenhouse / Lever / Ashby job board
jobscout company add "Acme" --ats greenhouse --token acme --city Ahmedabad --type product

# a small company with just a careers page
jobscout company add "Local Soft" --ats careers --careers-url https://example.com/careers --city Surat

# a whole list at once (name,website,careers_url,ats,ats_token,city,type,priority)
jobscout company import my_companies.csv

# let it find IT offices in your city, then their careers pages
jobscout discover overpass --city Ahmedabad
jobscout discover detect
```

**3. Scan, then look.**
```bash
jobscout scan      # polite, cached, respects robots.txt; first run is the baseline
jobscout today     # new roles worth your time
```

**4. Act on what you see.**
```bash
jobscout apply <id>                        # you applied yourself; it never shows again
jobscout skip <id> --reason wrong_stack    # wrong_city | service_company | low_pay | wrong_stack | bond | other
jobscout snooze <id> --days 7
jobscout explain <id>                      # the full score, filters and history
```

**5. Make it daily.** Templates for cron, macOS launchd and a systemd timer are in [`deploy/`](deploy/); see [docs/server.md](docs/server.md). If your computer was off, `jobscout today` catches up first.

**Already applied somewhere before you installed this?** Record it so it never shows up again and you get a follow-up reminder: use **Add → A job you already applied to** in the app, or `jobscout applied "Acme" --role "Python Developer" --date 2026-11-01`.

## Paste anything

Got a job post on WhatsApp, Telegram or from a placement cell? Turn it into a scored lead:
```bash
pbpaste | jobscout paste                 # macOS.   Linux: wl-paste | jobscout paste   (or xclip -o)
jobscout import-email alert.eml          # saved job-alert emails; links are listed, never opened
```
Or use **Add → Paste a job post** in the app (`jobscout`).

## I want to…

| I want to… | Run |
|---|---|
| Use buttons instead of commands | `jobscout` (opens the app in your browser) |
| Set up from my resume with an AI | open `jobscout`, copy the prompt, paste the JSON back (or `jobscout profile-prompt`) |
| Know what to do next | `jobscout next` |
| See today's best leads | `jobscout today` |
| Understand one score | `jobscout explain <id>` |
| See what my filters removed | `jobscout today --show-excluded` |
| Track my applications and follow-ups | the **Applied** tab, or `jobscout tracker` · `jobscout followups` |
| Record a job I applied to earlier | **Add** tab, or `jobscout applied "Acme" --role "..."` |
| Reuse answers (notice period, links) | `jobscout answers set notice_period "Immediate"` |
| Learn what skills I'm missing | `jobscout gaps` (each gap comes with a two-week project) |
| Check my resume against the roles I want | `jobscout resume-check cv.txt` (shows keywords; never rewrites it) |
| Find who I know at a company | `jobscout connections Connections.csv` then `jobscout referral <id>` |
| Get a weekly summary | `jobscout report` |
| Check a company that keeps failing | `jobscout attention` |
| Back up or move to another PC | `jobscout export backup.zip` · `jobscout import backup.zip --force` |
| Prove it never needs a key | `jobscout doctor` |

## What it understands (the India-specific part)

- **Experience:** "0-1 yrs", "3-5 years", "SDE-2", "Trainee", "GET", "Associate", "Intern".
- **Pay:** "12-18 LPA", "₹1.2L/month", "₹15,00,000 p.a.", with **stipend kept apart from CTC**. Dollar and euro figures are never read as rupees.
- **Eligibility:** "2025/2026 batch", "60% throughout", allowed degrees, "no backlogs".
- **Terms:** bonds, service agreements, training periods, notice periods ("30 days max", "immediate joiners").
- **Places:** Bengaluru/Bangalore, Gurugram/Gurgaon, Pimpri-Chinchwad, "Bengaluru / Pune / Hyderabad", micro-markets like SG Highway and GIFT City. City packs cover Gujarat, Madhya Pradesh, Rajasthan, Maharashtra tier-2, South tier-2 and the big hubs.
- **Skills:** "React.js" = "ReactJS" = "React". "C", "C++" and "C#" stay different.

## How a score is made

Every lead is scored from fixed weights, deterministic and with no AI model. You can change the weights in `config.yaml`.

| Fresher mode | | Switcher mode | |
|---|---|---|---|
| Skills you can show | 25 | Skill depth | 30 |
| Fresher-friendliness | 20 | Level fit (no step down) | 20 |
| City and commute | 15 | Pay vs expected CTC | 20 |
| Learning value | 15 | Notice period fit | 10 |
| Pay (neutral if unstated) | 10 | City | 10 |
| Terms (bond, conversion) | 10 | Terms | 5 |
| Freshness | 5 | Freshness | 5 |

Hard filters run first (batch, degree, CGPA, city, bond, pay floor, deal-breakers, your block list). A small **feedback loop** nudges later scores from your skips and saves: it needs three skips of one kind, shows every nudge as its own line, is capped, and never changes a filter for you (`jobscout feedback show`, `jobscout feedback reset`).

## Switcher mode (changing companies, quietly)

Hides roles below your level, roles asking far more than you have, pay under about 90% of your expected CTC, and roles whose joining window is shorter than your notice (unless you can buy it out). Blocks your current employer, its clients and anyone you list, even when a posting only *mentions* them. **Discreet mode** writes no digest files and gives the dashboard a neutral title. Try it: `jobscout demo --mode switcher`.

## Private by design

- **No account, API key, login or paid service.** Not now, not as an option.
- **Enforced in code:** one module does all network access; every adapter declares its hosts; any other host is blocked, including after a redirect; a test fails if adapter code reads an environment variable or mentions an auth header. `jobscout doctor` lists every host it may contact.
- **Polite:** one request per company per run, at least 1 second between requests to a host, honest User-Agent, 20-hour cache, bounded retries, robots.txt honoured for careers pages. A failing company is paused rather than hammered (`jobscout attention`).
- **Local files:** `~/.jobscout` (change with `--home`). Your profile, database and exports are git-ignored.
- **The app:** localhost only, no JavaScript, no CDN, a CSRF token on every form, and a strict content-security policy. A private-network mode with a local password exists for a trusted LAN; read [docs/server.md](docs/server.md) first.

## What it will never do

Apply for you. Send messages or emails. Fill forms. Log in anywhere. Solve CAPTCHAs. Scrape Naukri, LinkedIn, Indeed, Foundit, Glassdoor, Wellfound, Instahyre, Cutshort or Internshala (use paste and saved emails for those). Tell you a job is a scam: it shows *signs to check* and the evidence, and you decide. It does not use an AI model to score; an optional local-model rephrase exists (`jobscout explain <id> --rephrase`) but it can never change a score.

## How well does it work? (honest status)

Version 0.8. 380+ offline tests pass. The table is what has actually been tried.

| | Status |
|---|---|
| Greenhouse, Lever, Ashby | **Run on real public boards** (Stripe 692 roles, Palantir 159, Linear 22). Running against real data found and fixed 9 bugs that the synthetic tests had missed. |
| Remotive, RemoteOK feeds | Run live once. Opt-in; they require attribution and forbid republishing. |
| Company careers pages | Run on 4 real Ahmedabad software companies. Two list openings as text (read correctly), one loads its openings with JavaScript (JobScout sees nothing, and will not guess), one forbids robots (skipped). |
| OpenStreetMap discovery, local-model rephrase | **Never run live.** Tested on made-up responses only. |
| Fresher results on real Indian data | **Thin.** The real boards tried had almost no entry-level India engineering roles. The fresher path is mostly exercised on synthetic data. |
| Windows, Linux | Not tested by me. |
| The app (dashboard) | Redesigned in 0.6. Clicked through once in a real browser (first run, demo data, recording an earlier application) and covered by automated tests; not used for real over days. Layout was checked at desktop and phone widths, light mode mainly. |

**Small-city coverage starts slow.** There is no bundled list of real companies, on purpose (every row has to be verified first). Your list grows from the companies you add, the leads you paste and the discovery commands, over days and weeks. Always check a posting yourself before you apply or pay anything.

## Updating

Updates are **off by default**: JobScout never contacts GitHub about them on its own. To update by hand: `cd JobScout && git pull` (and `pip install -e .` if the release notes mention dependencies). Or opt in, in the app (**More, then Updates**) or with `jobscout update --mode notify`: it checks at most once a day, shows a banner, and you press **Update now**. There is also an optional "update by itself when safe" mode: official repo only, tagged releases only, fast-forward only, a clean copy, a day's cooldown, no dependency changes, and a one-step rollback (`jobscout update --rollback`). Your data is never touched. Full details: [docs/updating.md](docs/updating.md).

## Troubleshooting

| Problem | Try |
|---|---|
| `jobscout: command not found` | Activate the virtualenv: `. .venv/bin/activate` |
| Today is empty | `jobscout today --show-excluded` shows what was filtered and why; `jobscout next` suggests a step |
| A company shows errors | `jobscout attention`. After 3 failures it is paused; the cause is usually a changed page or board name |
| A careers page finds nothing | Its openings may load with JavaScript. Use the company's job board if it has one, or paste the lead |
| I edited `profile.yaml` | `jobscout rescore` |
| `Address already in use` / port busy | Fixed in 0.6.3: JobScout now uses the next free port by itself (8766, 8767, ...) and opens that one. Run `jobscout` again and it reuses the window that is already open. Choose a port with `jobscout --port 9000`. Still seeing the old error? Update your copy: `git pull` |
| How do I get the latest version? | `git pull` in the JobScout folder, or turn on update notices: **More, then Updates** (see [docs/updating.md](docs/updating.md)) |
| I want to start over | Delete `~/.jobscout` (or the folder you gave to `--home`) |
| Remote jobs are missing | They are off by default (many remote fresher offers are fake). Set `remote: {opt_in: true}` in `profile.yaml` |

## The website

The website is the `site/` folder: one self-contained page plus its icons, 404 page, robots.txt and sitemap (no build step, no external files). The live copy runs on Cloudflare Pages at <https://jobscout-9jk.pages.dev>; `wrangler.toml` tells Cloudflare to publish only `site/` and not the rest of the repository. Any static host works the same way (GitHub Pages, Netlify, an S3 bucket): publish the contents of `site/`. To preview it, open `site/index.html` in a browser.

## Come and help (everyone is welcome)

JobScout is free, MIT licensed and built in the open. It gets better with every company, city and bug someone adds, and **you do not need to be an expert**. If you are a fresher looking for work, you already know what is missing.

| You could… | Takes | Needs |
|---|---|---|
| **Add a company** in your city: verify its public careers page or job board and add one row to a pack | 15 min | A browser |
| **Add your city**: aliases and neighbourhoods, a few lines of YAML | 15 min | A text editor |
| **Try it and report back**, especially on **Windows or Linux**, which I have not tested | 20 min | The demo |
| **Improve the words**: clearer docs, screenshots, Hindi or Gujarati translations | any | No code |
| **Teach it a careers page** it cannot read: save the layout as a test, adjust the parser | 1-2 h | Python |
| **Build a source, score rule or agent skill**, with tests and a saved fixture | a weekend | Python |

**Ground rules:** public pages only · no API keys or accounts · verified data only (no copied directories) · tests for every change · never put personal data in an issue or a pull request · be kind.

**Start in ten minutes:**
```bash
git clone https://github.com/KishanVyas308/JobScout && cd JobScout
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q                 # everything passes offline
jobscout pack check       # validates the city and company packs
```
Then read [docs/contributing.md](docs/contributing.md), pick a row from the table, and open a pull request or an issue. Small, honest contributions are the best kind. AI agents working in this repo must follow [AGENTS.md](AGENTS.md); skills and subagents are in `.claude/`. Please be kind: see the [code of conduct](CODE_OF_CONDUCT.md).

## More

[Contributing guide](docs/contributing.md) · [Updating](docs/updating.md) · [Server and deployment](docs/server.md) · [Source cards](docs/sources/) (what each data source is, its terms, and whether it was checked live) · [Changelog](CHANGELOG.md)

MIT licensed. Made for everyone who is tired of refreshing five job sites. Built in the open; come and help.
