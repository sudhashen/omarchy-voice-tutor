#!/usr/bin/env bash
# Watch the tutor repo; 30 s after the last change, run autosync.sh.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
EXCLUDE='(^|/)(\.git|__pycache__|\.venv)(/|$)|\.(log|out|bak)(\.|$)|usage\.jsonl'

# Sync once at start-up to catch anything made while the watcher was off.
./autosync.sh

while true; do
  # Block until something changes (zero CPU while idle).
  inotifywait -qr -e modify,create,delete,move --exclude "$EXCLUDE" . >/dev/null
  # Debounce: keep waiting until 30 s pass with no further changes.
  while inotifywait -qr -t 30 -e modify,create,delete,move --exclude "$EXCLUDE" . >/dev/null; do :; done
  ./autosync.sh
done
