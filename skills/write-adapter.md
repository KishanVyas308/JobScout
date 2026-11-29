---
name: write-adapter
description: Write a new source adapter plus its fixture, source card and tests. Use when adding a public job-data source.
---
# Write an adapter
Reject the source if it needs an account, key, login, or its terms forbid automated reads.
1. Fill `docs/sources/_TEMPLATE.md` as `docs/sources/<name>.md` (URL, terms link, rate limit, hosts, date checked, whether live-verified).
2. Save a real-shaped response (synthetic or properly licensed) in `fixtures/`.
3. Subclass `sources.base.Adapter`: set `name`, `hosts` (exact), `url()`, `parse()` returning `RawJob`s. Register it in `sources/__init__.py`.
4. Add tests parsing the fixture. `tests/test_guards.py` must still pass: no env reads, no auth headers, no extra hosts.
5. Only `net.Fetcher` may touch the network. Run `pytest` and `jobscout doctor`.
