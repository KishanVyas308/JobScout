---
name: add-company
description: Add a company to the user's JobScout list and find its public ATS board or careers page. Use when the user names a company or pastes a company list.
---
# Add a company
1. Find the company's own careers page. Only use public pages; no login, no CAPTCHA.
2. Detect the ATS from the careers URL: `boards.greenhouse.io/<token>`, `jobs.lever.co/<token>`, `jobs.ashbyhq.com/<token>`. Otherwise use `--ats careers --careers-url <url>`.
3. Check the site's terms and robots.txt allow automated reads. If unsure, do not add it; tell the user.
4. `jobscout company add "<Name>" --ats <greenhouse|lever|ashby|careers> --token <token> --city <City> --type <product|startup|gcc|mnc|service|local_software_house>`
5. `jobscout scan --company "<Name>"` and report the real result. Say if the token or page could not be verified.
Do not copy rows from third-party directories whose terms restrict reuse.
