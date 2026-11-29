# Source card: RemoteOK (remote feed, opt-in)

| Field | Value |
|---|---|
| What it reads | Public remote-jobs JSON feed; entries open to India or worldwide only |
| URL | `https://remoteok.com/api` |
| Terms of use | The feed's own legal field requires a follow link back and naming Remote OK as the source, and forbids using its logo without permission. No rate limit stated. **Do not republish or share digests containing these leads; never use their logo.** |
| Rate limit | Not stated. JobScout: one request per week by default, >= 1 s between requests. |
| Hosts contacted | `remoteok.com` (only after `jobscout feed enable remoteok`) |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/feeds/remoteok.json` (**synthetic**; the live response was also parsed once, see Date checked) |
| Date checked | 2026-11-29. **Live-verified: YES**: HTTP 200, 4 roles kept after the India/worldwide filter (the first array element is a legal notice and is skipped). The endpoint is not formally documented; the shape is the observed one. |
| Known gaps | Remote roles are hidden unless your profile opts in. Many remote 'fresher' offers elsewhere are fake or fee-based; these feeds are not vetted for that. |
