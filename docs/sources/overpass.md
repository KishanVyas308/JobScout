# Source card: OpenStreetMap Overpass (company discovery)

| Field | Value |
|---|---|
| What it reads | OSM nodes/ways tagged `office=it` inside a named administrative area (name + website only) |
| URL pattern | `https://overpass-api.de/api/interpreter?data=<query>` (GET) |
| Terms of use | https://wiki.openstreetmap.org/wiki/Overpass_API and the public-instance usage policy; data licence ODbL (attribution required). **Not re-read for this card.** |
| Rate limit | Public instance asks for fair use; JobScout caches a city for 30 days and makes one request per command |
| Hosts contacted | `overpass-api.de` (only for `jobscout discover overpass`) |
| Needs key / login | No |
| robots.txt | Not consulted (documented public API) |
| Fixture | `fixtures/inputs/overpass_ahmedabad.json` (**synthetic**) |
| Date checked | 2026-11-29. **Live-verified: NO.** |
| Known gaps | OSM coverage of small Indian IT offices is patchy; names only, no hiring status. City name is sanitised before it enters the query. |
