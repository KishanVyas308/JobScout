# Source card: RemoteOK (remote feed, opt-in)

| Field | Value |
|---|---|
| What it reads | Public remote-jobs JSON feed; entries open to India or worldwide only |
| URL | `https://remoteok.com/api` |
| Terms of use | https://remoteok.com/api — **not re-read for this card; verify before relying on it.** RemoteOK requires linking back to the original posting and crediting RemoteOK as the source (done: 'via RemoteOK' and the original URL are shown). Do not remove the legal notice element when re-publishing the raw feed. |
| Rate limit | Not verified. Default: one request per week per feed, 20 h cache |
| Hosts contacted | `remoteok.com` (only after `jobscout feed enable remoteok`) |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/feeds/remoteok.json` (**synthetic**, shaped from memory of the public response) |
| Date checked | 2026-11-29. **Live-verified: NO.** |
| Known gaps | Remote roles are hidden unless your profile opts in. Many remote 'fresher' offers elsewhere are fake or fee-based; these feeds are not vetted for that. |
