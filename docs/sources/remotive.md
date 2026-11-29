# Source card: Remotive (remote feed, opt-in)

| Field | Value |
|---|---|
| What it reads | Public remote-jobs JSON feed; entries open to India or worldwide only |
| URL | `https://remotive.com/api/remote-jobs?category=software-dev` |
| Terms of use | README (github.com/remotive-io/remote-jobs-api): requires linking back to Remotive AND naming it as the source; "Please do not submit Remotive jobs to third Party websites"; listings are delayed 24 h; excessive requests (over 2x/minute) are blocked and it advises max 4 requests a day. **Do not republish or share digests containing these leads.** |
| Rate limit | Documented: <= 4 requests/day advised. JobScout: one request per week by default. |
| Hosts contacted | `remotive.com` (only after `jobscout feed enable remotive`) |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/feeds/remotive.json` (**synthetic**; the live response was also parsed once, see Date checked) |
| Date checked | 2026-11-29. **Live-verified: YES**: HTTP 200, 8 roles kept after the India/worldwide filter. Terms read from the README. |
| Known gaps | Remote roles are hidden unless your profile opts in. Many remote 'fresher' offers elsewhere are fake or fee-based; these feeds are not vetted for that. |
