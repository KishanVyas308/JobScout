# Updating JobScout

Updates are **off by default**. JobScout never contacts GitHub about updates unless you turn them on or press a button. You choose how much you want it to do.

## The three modes

| Mode | What happens | Contacts GitHub |
|---|---|---|
| **Off** (default) | Nothing. You update by hand with `git pull` (see below), or use "Check now". | Never on its own |
| **Tell me** (`notify`) | When the app starts, at most once a day, it checks for a new release and shows a banner. You press **Update now**. | Once a day, when the app starts |
| **Update by itself when safe** (`auto`) | Like Tell me, and it also installs the release for you, but only if every safety rule below holds. Otherwise it just tells you why it did not. | Once a day, when the app starts |

Choose in the app (**More, then Updates**) or in a terminal:

```bash
jobscout update --mode notify      # or: off, auto
jobscout update --status           # what is known; contacts nobody
jobscout update --check            # check now (contacts GitHub because you asked)
jobscout update                    # check, then offer to update
jobscout update --yes              # update without asking
jobscout update --rollback         # go back to the version before the last update
```

For a server, a timer can run `jobscout update --auto`: it follows your mode quietly. Pair it with the daily timer in `deploy/` (see [server.md](server.md)).

## What "safe" means (all of these, every time)

1. **Official repository only.** The clone's `origin` must be `github.com/KishanVyas308/JobScout`. A fork or any other source is refused.
2. **Releases only, never random commits.** It moves to the latest *tagged release*, even if the main branch has newer unreleased work.
3. **Fast-forward only** (`git merge --ff-only`). It never overwrites or discards your work. If your copy has its own commits, it refuses and explains.
4. **Clean copy.** No uncommitted changes to tracked files, and you are on the `main` branch.
5. **A day's cooldown** (auto mode). A release must be public for 24 hours first, which leaves time to pull back a bad release.
6. **No dependency changes** (auto mode). If a release needs `pip install -e .`, it tells you instead of applying it.

Your profile, database and settings live in `~/.jobscout`, outside the repository, so an update never touches them.

## After an update

- **Restart JobScout.** If auto mode applied an update while the app was starting, it restarts itself into the new version.
- If a release says it changes dependencies, run `pip install -e .` once.
- Something wrong? `jobscout update --rollback` (or **Go back one version** on the Updates page) returns to the previous version, but only if you have not changed your copy since the update, so it can never lose your work.

## Updating by hand (no setup needed)

```bash
cd JobScout
git pull
pip install -e .        # only needed if the release notes mention new dependencies
```

To be told about releases without turning anything on in JobScout, use GitHub's **Watch, then Custom, then Releases** button on the repository page.

## What this does not do

- It does not run code from a download or from release notes: only the repository's own tagged commits, through git.
- Releases are **not cryptographically signed yet**. The trust you place in an update is the trust you place in the repository and its owner. If that is not acceptable to you, leave updates off.
- A copy that was not installed from a git clone cannot update itself; it shows the reinstall command instead.
- Checking tells GitHub that this computer asked about JobScout (it sees your IP address, as any website does). That is why the default is off.

## Hosts

`jobscout doctor` lists them: `api.github.com` (the version check, through JobScout's own allowlisted network code, no account or key) and `github.com` (only when you apply an update, through `git`).
