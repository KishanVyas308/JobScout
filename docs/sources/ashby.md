# Source card: Ashby public job-posting API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Ashby public job-posting API) |
| URL pattern | `https://api.ashbyhq.com/posting-api/job-board/{name}` |
| Terms of use | Docs page shows an unauthenticated example; rate limits, attribution and automated-use terms are **not stated** there. |
| Rate limit | Not stated. JobScout: >= 1 s between requests, one request per board per run, 20 h cache. |
| Hosts contacted | `api.ashbyhq.com` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/ashby_demo-banyan.json` (**synthetic**; the live response was also parsed once, see Date checked) |
| Date checked | 2026-11-29. **Live-verified: YES** with one real public board: HTTP 200, 22 roles parsed. Docs mention `?includeCompensation=true`; JobScout does not request it yet, so pay is read from description text only. |
| Known gaps | Compensation fields are not parsed; pay is read from the description text only. |
