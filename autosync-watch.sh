#!/usr/bin/env bash
# Watch the tutor repo; 30 s after the last change, run autosync.sh.
# One listener runs the whole time and queues what it sees, so a change made WHILE a sync
# is running is not lost (2026-12-20: the old loop only listened between runs and missed those).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
EXCLUDE='(^|/)(\.git|__pycache__|\.venv)(/|$)|\.(log|out|bak)(\.|$)|usage\.jsonl'

# Sync once at start-up to catch anything made while the watcher was off.
./autosync.sh

# Blocks until something changes (zero CPU while idle).
inotifywait -mqr -e modify,create,delete,move --exclude "$EXCLUDE" --format . . |
while read -r _; do
  # Debounce: keep reading until 30 s pass with no further changes.
  while read -r -t 30 _; do :; done
  ./autosync.sh
done
exit 1   # the listener ended: let systemd restart us
