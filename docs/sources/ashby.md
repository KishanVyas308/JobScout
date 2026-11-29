# Source card: Ashby public job-posting API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Ashby public job-posting API) |
| URL pattern | `https://api.ashbyhq.com/posting-api/job-board/{name}` |
| Terms of use | https://developers.ashbyhq.com/docs/public-job-posting-api — **not re-read for this card; verify before relying on it** |
| Rate limit | Not verified. JobScout applies >= 1 s between requests to a host and a 20 h response cache |
| Hosts contacted | `api.ashbyhq.com` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/ashby_demo-banyan.json` (**synthetic**, shaped like the public response) |
| Date checked | 2026-11-29, from documentation as known at build time. **Live-verified: NO.** No request was made to this host while building. |
| Known gaps | Compensation fields are not parsed; pay is read from the description text only. |
