# Source card: Lever Postings API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Lever Postings API) |
| URL pattern | `https://api.lever.co/v0/postings/{company}?mode=json` |
| Terms of use | https://github.com/lever/postings-api — **not re-read for this card; verify before relying on it** |
| Rate limit | Not verified. JobScout applies >= 1 s between requests to a host and a 20 h response cache |
| Hosts contacted | `api.lever.co` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/lever_demo-kite.json` (**synthetic**, shaped like the public response) |
| Date checked | 2026-11-29, from documentation as known at build time. **Live-verified: NO.** No request was made to this host while building. |
| Known gaps | EU-hosted boards use a different host (api.eu.lever.co); not supported yet. |
