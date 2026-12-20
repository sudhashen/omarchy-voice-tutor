# Rules for any assistant or person changing this project

This folder syncs to GitHub automatically, 30 seconds after files change.

## Every change needs a reason, written first

Before your first edit, record in one plain sentence WHY the change is being made:

    ./why "Bar showed 'Tutor off' after a restart; make the widget re-read its files"

- Write the reason BEFORE editing, not after: the sync can fire while you are still working.
- Say why (the problem or the request), not just what. "Fix bug" is not a reason.
- The user sees your reason on screen before it is published and may add to it, so write it for them: plain words, no jargon.
- The sync fires 2 minutes after the last change and uses up the waiting reason.
- One line per distinct change. A long job with several parts gets a line before each part.
- This is enforced, not optional. `autosync.sh` holds any change that has no reason, shows
  "changes need a reason" on the top bar, and after 10 minutes publishes it with a
  machine-written reason marked "(inferred)". Inferred entries are a failure to follow this rule.
- Do not edit `docs/CHANGELOG.md` by hand and do not run git commit or push; the sync does both.

## Other standing rules

- Back up a file before a risky edit (`name.bak.YYYYMMDD`).
- Run `tests/run.sh` after changing code.
- Restart the tutor (`./stop.sh`, `./start.sh`) only when its state is `ready`.
- Read `README.md` and `docs/HISTORY.md` for how the pieces fit and why they are the way they are.
