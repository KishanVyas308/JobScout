---
name: add-city-pack
description: Add or extend a city pack (aliases, micro-markets, commute clusters). Use when a city or area is missing or mis-resolved.
---
# Add a city pack
1. Edit or create `packs/cities/<state>.yaml` (format in `docs/contributing.md`). Names must be unique across all packs; keep the canonical name unaccented and current (Bengaluru, Mysuru, Gurugram).
2. Add aliases people really write in postings, and micro-markets only if you are sure they exist. Set `cluster` only for places that share a daily commute; set `hub: true` only for the big hubs.
3. Add one parametrised case per new alias to `tests/test_phase3.py::test_new_city_packs`. Run `pytest -q`.
4. Do not invent rents, salaries or company lists. Say what you could not verify.
