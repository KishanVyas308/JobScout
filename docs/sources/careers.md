# Source card: company careers pages

| Field | Value |
|---|---|
| What it reads | A careers page the **user supplied** for a company: `JobPosting` JSON-LD, "email your CV" and walk-in lines, and a text diff against the last stored copy |
| Hosts contacted | Only the host of each `careers_url` the user added (added to the allowlist automatically, shown by `jobscout doctor`) |
| Terms of use | Per site. The user is responsible for adding only sites whose terms allow automated reads |
| robots.txt | **Consulted** for every request; a 401/403/5xx on robots.txt is treated as "do not fetch" |
| Rate limit | >= 1 s between requests to a host; one request per company per run |
| Fixture | `fixtures/demo/day1/careers_sutra-demo.html`, `day2/...` (synthetic) |
| Date checked | 2026-11-29. **Live-verified: PARTLY.** Homepage detection and the careers adapter ran against 4 real Ahmedabad software companies' public pages (one page each). robots.txt was honoured: one company (Bacancy) disallows its homepage and was skipped. Three pages were read: two listed openings as plain text (extracted), one had testimonials and JavaScript-loaded openings (correctly yielded no jobs). None used JobPosting JSON-LD. **Site terms were NOT read for these companies**; the pages were fetched once, politely, with robots.txt honoured. |
| Known gaps | Openings rendered by JavaScript (e.g. some company pages) are invisible to a static fetch; those need the company's real ATS board or a pasted lead. Text extraction only looks inside an 'Open positions'-style section and ends each card at Apply/View; unusual layouts will be missed rather than guessed. No sitemap crawling or link-following to ATS boards yet. |
