---
name: onboard-profile
description: Help a fresher set up profile.yaml (degree, batch, skills, cities, pay floor, bond limit) and validate it. Use when the user wants to start or edit their JobScout profile.
---
# Onboard a profile
1. Never read the user's existing `profile.yaml` aloud or paste it anywhere; edit it only to apply answers they give.
2. Ask in this order: degree + graduation year + CGPA + backlogs; target role families; skills, each marked `comfortable`, `project` (used in a project) or `learning`; **home city first**, then accepted cities; relocation; minimum stipend/CTC (or "learning matters more"); bond limit in months (0 = none); deal-breakers; remote opt-in (default off; warn that many remote fresher offers are fake or fee-based).
3. Run `jobscout init` for the interactive wizard, or write the YAML and run `jobscout init --from-file <file>`.
4. Confirm with `jobscout layer score` on a sample or `jobscout today --peek`. Say which fields were left blank.
Never invent CGPA, skills or projects.
