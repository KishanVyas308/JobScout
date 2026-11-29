# Source card: Greenhouse Job Board API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Greenhouse Job Board API) |
| URL pattern | `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` |
| Terms of use | Docs (docs.greenhouse.io/job-board.html) say reads need no auth and only the application POST needs Basic auth; "Requests may be rate limited for security and traffic reasons". No attribution or automated-use clause found on that page. |
| Rate limit | No numbers published. JobScout: >= 1 s between requests, one request per board per run, 20 h cache. |
| Hosts contacted | `boards-api.greenhouse.io` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/greenhouse_demo-nimbus.json` (**synthetic**; the live response was also parsed once, see Date checked) |
| Date checked | 2026-11-29. **Live-verified: YES** with one real public board: HTTP 200, 692 roles parsed, ~5 MB+ with `content=true` (this exposed a 5 MB response cap that truncated it; now 30 MB and never truncates silently). Terms read from the docs page, not a legal review. |
| Known gaps | Response shape taken from public docs; a real board should be checked against the fixture before trusting the parser. |
