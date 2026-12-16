#!/usr/bin/env bash
# Auto-commit and push the voice tutor repo. Run by autosync.timer.
set -u
cd "$(dirname "$(readlink -f "$0")")" || exit 1

# Commit any local changes (respects .gitignore).
if [ -n "$(git status --porcelain)" ]; then
  git add -A
  git commit -q -m "Auto-sync $(date '+%Y-%m-%d %H:%M')" || exit 1
fi

# Push if we are ahead of GitHub.
git fetch -q origin || exit 0   # offline: try again next time
if [ -n "$(git log origin/main..HEAD --oneline)" ]; then
  git pull -q --rebase origin main || { echo "autosync: rebase failed" >&2; exit 1; }
  git push -q origin HEAD:main || { echo "autosync: push failed" >&2; exit 1; }
fi
