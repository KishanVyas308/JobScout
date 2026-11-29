---
name: setup-server
description: Set up JobScout on the user's own always-on machine (daily timer, backups, optional private-network dashboard). Ask before every system change.
---
# Set up a server
Follow `docs/server.md`. Rules: ask before each system change (installing, enabling a timer, opening a port); show the exact command first.
1. `pipx install .` (or a venv). Run `jobscout doctor`.
2. Install the timer from `deploy/` (systemd user timer, cron or launchd). Persistent=true gives catch-up after downtime.
3. Backups: `deploy/backup.sh`. Export/import moves everything to another machine: `jobscout export f.zip` / `jobscout import f.zip`.
4. Dashboard: keep it on 127.0.0.1 and use an SSH tunnel. Only if the user insists on a private network: `jobscout set-password`, then `serve --host <private IP>`. Never a public IP, never port-forwarding, never 0.0.0.0.
