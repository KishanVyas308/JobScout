# Source card: Lever Postings API

| Field | Value |
|---|---|
| What it reads | Public job-board listing for one company (Lever Postings API) |
| URL pattern | `https://api.lever.co/v0/postings/{company}?mode=json` |
| Terms of use | README (github.com/lever/postings-api): no key for reads (key only for the application POST); says "These jobs may be scraped by third parties." No attribution clause found. |
| Rate limit | No read limit stated (429 documented only for application POSTs). JobScout: >= 1 s between requests, one request per board per run, 20 h cache. |
| Hosts contacted | `api.lever.co` |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/demo/day1/lever_demo-kite.json` (**synthetic**; the live response was also parsed once, see Date checked) |
| Date checked | 2026-11-29. **Live-verified: YES** with one real public board: HTTP 200, 159 roles parsed. EU-hosted boards use `api.eu.lever.co`, which is not supported yet. |
| Known gaps | EU-hosted boards use a different host (api.eu.lever.co); not supported yet. |
