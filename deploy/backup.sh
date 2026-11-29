#!/bin/sh
# One-file backup of your database + profile (private! contains your profile). Usage: deploy/backup.sh [dest-dir]
set -eu
DEST="${1:-$HOME/jobscout-backups}"
mkdir -p "$DEST"
jobscout export "$DEST/jobscout-$(date +%Y%m%d).zip"
ls -1t "$DEST"/jobscout-*.zip | tail -n +15 | xargs -r rm -f   # keep the newest 14
