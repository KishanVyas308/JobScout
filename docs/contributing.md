# Contributing to JobScout

**Everyone is welcome.** You do not need to be an expert, and you do not need to write code. If you are a fresher in a tier-2 city, you already know which companies, cities and words are missing, and that knowledge is worth more than any clever patch.

Be kind (see the [code of conduct](../CODE_OF_CONDUCT.md)). Small, honest contributions are the best kind.

## Start in ten minutes

```bash
git clone https://github.com/KishanVyas308/JobScout && cd JobScout
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q                 # everything passes offline, no network needed
jobscout pack check       # validates the city and company packs
```
Make a branch, change one thing, run both commands again, and open a pull request. If you are unsure, open an issue first and ask; there are no silly questions.

## Pick something

| Way to help | Time | You need |
|---|---|---|
| [Add a company](#add-a-company) | 15 min | A browser |
| [Add your city](#add-a-city) | 15 min | A text editor |
| [Try it and report back](#try-it-and-report-back) (Windows and Linux are untested) | 20 min | The demo |
| [Improve the words](#improve-the-words) | any | No code |
| [Teach it a careers page](#teach-it-a-careers-page) | 1-2 h | Python |
| [Add an adapter, a rule or a skill](#add-an-adapter) | a weekend | Python |

## Ground rules (the project's promises)

- **Public pages only.** Never log in, never get past a CAPTCHA or a block, never scrape Naukri, LinkedIn, Indeed, Foundit, Glassdoor, Wellfound, Instahyre, Cutshort or Internshala.
- **No API keys, accounts or paid services.** Not even as an option. A test fails if code reads a key.
- **Verified data only.** Never copy rows from directories whose terms restrict reuse, and never paste a company list you cannot explain.
- **JobScout never applies, messages or contacts anyone.** It drafts; people send.
- **Privacy.** Never put your profile, CGPA, contacts or database in an issue, a pull request or a fixture.
- **Be honest.** If something is unverified, say so (the source cards and the README status table show how).
- **Tests for every change**, and a saved fixture for every new source.

## Add a company

Edit your own list (`jobscout company add ...`, or the **Add** page in the app). To contribute a row to a shared pack, verify it first and say how in your pull request:

1. The company exists and hires in that city (link to a public page).
2. The board or careers URL works (`jobscout scan --company "<Name>"`).
3. The site's terms and robots.txt allow automated reads of that page.

CSV columns: `name,website,careers_url,ats,ats_token,city,type,priority` (`ats` = greenhouse | lever | ashby | careers; `type` = product | startup | gcc | mnc | service | local_software_house; `priority` = watch | normal | quiet). Rows go in `packs/companies/`. Do not paste rows from third-party directories.

## Add a city

Create or extend `packs/cities/<state>.yaml`:
```yaml
cities:
  - name: Vadodara
    state: Gujarat
    aliases: [Baroda]
    cluster: <optional shared-commute group>
    hub: false              # true only for the big hubs (Tier C by default)
    micro_markets:
      - {name: Alkapuri, aliases: []}
```
Add a case to `tests/test_phase3.py::test_new_city_packs` for each new alias. Do not add rents or prices without a cited source.

## Try it and report back

Run the demo (`jobscout`, then **Try with demo data**), then try your own profile. Use the "I tried it" issue template and tell us the operating system, what you did, what you expected and what happened. Windows and Linux reports are especially valuable because the maintainer has only used macOS. Do not paste personal data.

## Improve the words

Clearer wording in the README, the docs and the app is a real contribution. Translations (Hindi, Gujarati and others) are welcome: open an issue and we will agree on a `docs/<language>/` folder. Plain language is a feature.

## Teach it a careers page

If a company lists openings as text but JobScout finds none, save the page text (strip anything personal) under `fixtures/inputs/careers/`, add the layout to `tests/test_real_data_regressions.py`, and adjust `extract_openings` in `src/jobscout/sources/careers.py`. Keep it conservative: **missing a job is better than inventing one.** Pages that load their openings with JavaScript cannot be read this way; say so in the issue.

## Add an adapter

Use `.claude/skills/write-adapter/SKILL.md` (plain Markdown, readable by any agent): a source card from `docs/sources/_TEMPLATE.md`, a fixture, the adapter with its exact `hosts`, registration in `sources/__init__.py`, and tests. `tests/test_guards.py` must stay green.

## Add a normaliser rule

Add the failing case to `tests/test_normalise.py` first, using real phrasing from postings with company details removed. Then fix the parser. Rules found on real data go in `tests/test_real_data_regressions.py`.

## Add a skill project idea

`packs/taxonomy/project_ideas.yaml`: one entry per taxonomy skill with `title`, `builds_on`, `week1`, `week2`, `deliverable`, `interview_line`. Write original, finishable, honest plans.

## Check your work

```bash
pytest -q                                   # offline, fast
jobscout pack check                         # packs, CSVs and the taxonomy
jobscout pack check my_companies.csv        # your own file or folder
jobscout doctor                             # no host may need credentials
```
CI runs the same checks on every pull request. Report a broken page or board with the issue templates.

## Pull requests

Keep them small and focused, with a clear description of what changed and how you checked it. The pull request template has a short checklist. Reviews happen as soon as maintainers can; if it goes quiet, a friendly nudge is welcome.

## AI agents

Agents working in this repo must follow [AGENTS.md](../AGENTS.md): never auto-apply or contact anyone, public pages only, no key-based sources, tests and fixtures for every change, and say what is unverified.
