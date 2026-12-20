#!/usr/bin/env bash
# Auto-commit and push the voice tutor repo. Run by autosync.timer / the inotify watcher.
#
# Commit messages explain WHY, not just when:
#   - Whoever changes something (you or Claude) appends a line to docs/WHY-PENDING.txt:
#         <short reason, one line>
#     (Claude does this in the same turn as the change, so it is repeatable, not remembered.)
#   - This script turns those lines into the commit message body, lists the changed files,
#     appends the entries to docs/CHANGELOG.md with the date, and empties the pending file.
#   - With nothing pending, the message says so and lists the files, so gaps are visible.
set -u
cd "$(dirname "$(readlink -f "$0")")" || exit 1

PENDING=docs/WHY-PENDING.txt
CHANGELOG=docs/CHANGELOG.md

if [ -n "$(git status --porcelain)" ]; then
  mkdir -p docs
  [ -f "$CHANGELOG" ] || printf '# Changelog\n\nEvery change with the reason behind it, newest last. See HISTORY.md for the story.\n' > "$CHANGELOG"

  files=$(git status --porcelain | grep -v -E "$PENDING|$CHANGELOG" | sed 's/^...//' | head -12)
  [ -n "$files" ] || files=$(git status --porcelain | sed 's/^...//' | head -12)   # only docs changed
  nfiles=$(echo "$files" | grep -c .)
  why=""
  [ -s "$PENDING" ] && why=$(grep -v '^[[:space:]]*$' "$PENDING")

  if [ -n "$why" ]; then
    subject=$(echo "$why" | head -1 | cut -c1-70)
  else
    subject="Auto-sync $(date '+%Y-%m-%d %H:%M') (no reason recorded)"
  fi

  {
    echo
    echo "## $(date '+%Y-%m-%d %H:%M')"
    if [ -n "$why" ]; then echo "$why" | sed 's/^/- /'; else echo "- (no reason recorded)"; fi
    echo "  Files: $(echo "$files" | tr '\n' ' ')"
  } >> "$CHANGELOG"
  : > "$PENDING"

  msg=$(printf '%s\n\nWhy:\n%s\n\nFiles (%s):\n%s\n' "$subject" "${why:-(no reason recorded)}" "$nfiles" "$files")
  git add -A
  git commit -q -m "$msg" || exit 1
fi

# Push if we are ahead of GitHub.
git fetch -q origin || exit 0   # offline: try again next time
if [ -n "$(git log origin/main..HEAD --oneline)" ]; then
  git pull -q --rebase origin main || { echo "autosync: rebase failed" >&2; exit 1; }
  git push -q origin HEAD:main || { echo "autosync: push failed" >&2; exit 1; }
fi
