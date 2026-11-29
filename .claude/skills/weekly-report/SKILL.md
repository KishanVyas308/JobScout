---
name: weekly-report
description: Summarise the week: new leads, applications, follow-ups, companies failing, city and market notes. Automated weekly reports arrive in Phase 4.
---
# Weekly report
1. `jobscout report` writes `weekly-<date>.md/.html` to the digests folder from the user's own data (use `--json` to read it).
2. Summarise: what changed, what is due (`jobscout followups`), what needs fixing (`jobscout attention`), and the single most useful next step.
3. Say plainly that figures describe the user's own list, not the market, and quote how many roles back any pay figure. In discreet mode the command refuses; do not work around it.
4. Keep it local. Do not email or post it.
