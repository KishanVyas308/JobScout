# Source card: company careers pages

| Field | Value |
|---|---|
| What it reads | A careers page the **user supplied** for a company: `JobPosting` JSON-LD, "email your CV" and walk-in lines, and a text diff against the last stored copy |
| Hosts contacted | Only the host of each `careers_url` the user added (added to the allowlist automatically, shown by `jobscout doctor`) |
| Terms of use | Per site. The user is responsible for adding only sites whose terms allow automated reads |
| robots.txt | **Consulted** for every request; a 401/403/5xx on robots.txt is treated as "do not fetch" |
| Rate limit | >= 1 s between requests to a host; one request per company per run |
| Fixture | `fixtures/demo/day1/careers_sutra-demo.html`, `day2/...` (synthetic) |
| Date checked | 2026-11-29. Live-verified: NO (no real company page was fetched) |
| Known gaps | No sitemap crawling, no JS-rendered pages, no link-following to ATS boards yet |
