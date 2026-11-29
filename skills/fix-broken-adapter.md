---
name: fix-broken-adapter
description: Diagnose and fix a source adapter that started failing (changed JSON shape, new host, moved page). Use when jobscout attention lists a company or a scan reports parse errors.
---
# Fix a broken adapter
1. `jobscout attention` and `jobscout explain` show the error. Do not widen the host allowlist or add credentials to make it work.
2. Save the new response shape as a fixture next to the old one (strip anything personal). Write a failing test first.
3. Fix `parse()` in `src/jobscout/sources/`; keep old fixtures passing unless the source really changed.
4. Update the source card in `docs/sources/` (date checked; live-verified yes/no). Run `pytest -q` and `jobscout doctor`.
5. If the site now blocks automated reads or needs a login, stop: tell the user and remove the company's source instead of working around it.
