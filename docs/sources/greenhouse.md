# Source card: Greenhouse Job Board API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Greenhouse Job Board API) |
| URL pattern | `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` |
| Terms of use | https://developers.greenhouse.io/job-board.html — **not re-read for this card; verify before relying on it** |
| Rate limit | Not verified. JobScout applies >= 1 s between requests to a host and a 20 h response cache |
| Hosts contacted | `boards-api.greenhouse.io` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/greenhouse_demo-nimbus.json` (**synthetic**, shaped like the public response) |
| Date checked | 2026-11-29, from documentation as known at build time. **Live-verified: NO.** No request was made to this host while building. |
| Known gaps | Response shape taken from public docs; a real board should be checked against the fixture before trusting the parser. |
