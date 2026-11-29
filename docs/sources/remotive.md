# Source card: Remotive (remote feed, opt-in)

| Field | Value |
|---|---|
| What it reads | Public remote-jobs JSON feed; entries open to India or worldwide only |
| URL | `https://remotive.com/api/remote-jobs?category=software-dev` |
| Terms of use | https://remotive.com/api-documentation — **not re-read for this card; verify before relying on it.** Link back to the Remotive posting and name Remotive as the source (done: 'via Remotive' and the original URL are shown). Remotive asks API users not to poll heavily; JobScout fetches at most weekly by default. |
| Rate limit | Not verified. Default: one request per week per feed, 20 h cache |
| Hosts contacted | `remotive.com` (only after `jobscout feed enable remotive`) |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/feeds/remotive.json` (**synthetic**, shaped from memory of the public response) |
| Date checked | 2026-11-29. **Live-verified: NO.** |
| Known gaps | Remote roles are hidden unless your profile opts in. Many remote 'fresher' offers elsewhere are fake or fee-based; these feeds are not vetted for that. |
