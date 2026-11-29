---
name: parse-pasted-post
description: Turn pasted job text (WhatsApp, Telegram, placement-cell, LinkedIn) into a structured lead. Use when the user pastes a job post.
---
# Parse a pasted post
Paste-to-lead ships fully in Phase 2. Until then:
1. Pipe the text through the normaliser: `echo '{"title":"…","location":"…","description":"<pasted text>","company":{"name":"…"}}' | jobscout layer normalise`.
2. Report: city, experience, pay (stipend vs CTC), batch/degree rules, bond, contacts found.
3. Run `layer filter` and `layer score` and show reasons. Point out trust signs with their evidence; never call a post a scam.
4. Never contact the poster. Drafts only; the user sends.
