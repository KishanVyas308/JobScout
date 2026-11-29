---
name: triage-leads
description: Review today's JobScout leads with the user and record decisions (apply, save, skip with reason, snooze). Read-only until the user decides.
---
# Triage leads
1. `jobscout today --json` and summarise each lead: score, why, gaps, trust signs with evidence.
2. For filtered-out leads the user asks about: `jobscout today --show-excluded` or `jobscout explain <id>`.
3. Record only what the user decides: `jobscout apply <id>`, `save`, `skip --reason <wrong_city|service_company|low_pay|wrong_stack|bond|other>`, `snooze --days N`.
4. `apply` means the user applied themselves. You never apply, message, or fill forms.
