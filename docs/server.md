# Running JobScout on your own server

Everything below is on a machine you own. No cloud service, account or key is involved.

## 1. Install and check
```bash
pipx install .            # or: python3 -m venv ~/jobscout-venv && ~/jobscout-venv/bin/pip install .
jobscout init             # or copy your profile.yaml + database with `jobscout import`
jobscout doctor           # every host it may contact; none needs credentials
```

## 2. Run daily (with catch-up)
* **systemd (Linux):** copy `deploy/jobscout.service` and `deploy/jobscout.timer` to `~/.config/systemd/user/`, then
  `systemctl --user enable --now jobscout.timer`. `Persistent=true` runs a missed job at the next boot.
  For a server that should run while you are logged out: `loginctl enable-linger $USER`.
* **cron:** `deploy/cron.example`. **macOS:** `deploy/io.jobscout.daily.plist`.
* If a run is interrupted, the next `jobscout scan` resumes where it stopped. If the machine was off, `jobscout today` catches up first.

## 2b. Updates (optional)
Off by default. If you want the server to keep itself current, set `jobscout update --mode auto` once and add `jobscout update --auto` to the daily timer; it follows the mode quietly and only applies safe releases (see [updating.md](updating.md)). Otherwise update by hand with `git pull`.

## 3. Back up and move
```bash
deploy/backup.sh ~/jobscout-backups      # keeps the newest 14 exports
jobscout export backup.zip               # database + profile.yaml + config.yaml (private: contains your profile)
jobscout import backup.zip --force       # on the new machine
```

## 4. Dashboard
* **Default and recommended:** `jobscout serve` binds `127.0.0.1`. From another computer use an SSH tunnel:
  `ssh -L 8765:127.0.0.1:8765 you@server`, then open `http://127.0.0.1:8765`.
* **Private network (only if you must):** `jobscout set-password`, then `jobscout serve --host 192.168.x.y`.
  This is plain HTTP with Basic auth: the password and your leads are readable by anyone on that network.
  JobScout refuses `0.0.0.0`, public addresses and host names, locks out after 5 bad passwords for a minute,
  and answers only to loopback or private-IP `Host` headers. Never port-forward it to the internet.
* The password is a salted scrypt hash in your data folder. It is not an account and is not sent anywhere.

## 5. What not to do
Do not expose the dashboard publicly, do not store the data folder in a shared/synced public location,
and do not point the timer at sites whose terms forbid automated reads.
