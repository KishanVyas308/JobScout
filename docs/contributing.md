# Contributing

Ground rules: read [AGENTS.md](../AGENTS.md). No account/key sources, no scraping of sites whose terms forbid it, no copied private or
restricted-terms data. Tests must pass offline (`pytest -q`).

## Add a company
Edit your own list (`jobscout company add …` or a CSV). To contribute a row to a pack, verify first and say how:
1. The company exists and hires in that city (link to a public page).
2. The board/careers URL works (`jobscout scan --company "<Name>"`).
3. The site's terms/robots.txt allow automated reads of that page.
CSV columns: `name,website,careers_url,ats,ats_token,city,type,priority` (`ats` = greenhouse | lever | ashby | careers;
`type` = product | startup | gcc | mnc | service | local_software_house; `priority` = watch | normal | quiet).
Do not paste rows from third-party directories whose terms restrict reuse.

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
Add a test case to `tests/test_normalise.py` for each new alias.

## Add an adapter
Use `.claude/skills/write-adapter/SKILL.md` (or `skills/write-adapter.md`): source card from `docs/sources/_TEMPLATE.md`, a fixture, the adapter
(exact `hosts`), registration in `sources/__init__.py`, and tests. `tests/test_guards.py` must stay green.

## Check your pack before opening a pull request
```bash
jobscout pack check                      # the bundled packs
jobscout pack check my_companies.csv     # your file(s) or folder
```
It validates required fields, duplicate names and alias collisions, known ATS names, URL schemes, and rejects contact details and unsourced prices. CI runs it too.

## Add a skill project idea
`packs/taxonomy/project_ideas.yaml`: one entry per taxonomy skill with `title`, `builds_on`, `week1`, `week2`, `deliverable`, `interview_line`. Write original, finishable, honest plans; `pack check` verifies the shape.

## Add a normaliser rule
Add the failing case to `tests/test_normalise.py` first (real phrasing from postings, with company details removed).

## Careers pages that need work
If a company lists openings as text but JobScout finds none, save the page text (strip anything personal) under `fixtures/inputs/careers/`, add the layout to `tests/test_real_data_regressions.py`, and adjust `extract_openings` in `sources/careers.py`. Keep it conservative: missing a job is better than inventing one.
