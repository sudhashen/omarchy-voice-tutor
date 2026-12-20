#!/usr/bin/env bash
# Auto-commit and push the voice tutor repo. Run by autosync.timer / the inotify watcher.
#
# THE RULE (enforced here, so it holds for any assistant or person): no change is
# published without a reason.
#   - Before editing, whoever makes the change runs   ./why "one line saying why"
#     (or appends a line to docs/WHY-PENDING.txt). AGENTS.md / CLAUDE.md tell assistants so.
#   - With a reason waiting, this script commits: the reason is the message, the files are
#     listed, docs/CHANGELOG.md gets a dated entry, the pending file is emptied.
#   - With NO reason, the change is HELD: nothing is committed, the top bar shows
#     "N changes need a reason", and this script is called again after HOLD_SECS.
#   - Still no reason by then: a model reads the change and writes one, marked "(inferred)",
#     so the GitHub backup never stalls. An inferred reason says what changed and guesses why.
#   - While the tutor's overlay is running, every publish first shows a CARD with the reason
#     (overlay.qml reads sync-review.json; its buttons run ./sync-answer):
#       reason given  -> publishes by itself after REVIEW_SECS; the user can Add to it or Hold it
#       no reason     -> the card waits for the user to type one, up to HOLD_SECS, then infers
set -u
cd "$(dirname "$(readlink -f "$0")")" || exit 1

PENDING=docs/WHY-PENDING.txt
CHANGELOG=docs/CHANGELOG.md
HOLD_SECS=${AUTOSYNC_HOLD_SECS:-600}
STATE=${AUTOSYNC_STATE_DIR:-$HOME/.local/state/voice-tutor}
HOLD=$STATE/sync-hold.json          # read by the bar widget; outside the repo so it is not watched
REVIEW_SECS=${AUTOSYNC_REVIEW_SECS:-15}
REVIEW=$STATE/sync-review.json
DECISION=$STATE/sync-review.decision
mkdir -p "$STATE"

# For the bar: how many changes reached GitHub today, and where to look at them.
# Written on every exit of this script; the bar shows 0 once the date is no longer today.
sync_status() {
  local url n
  url=$(git remote get-url origin 2>/dev/null | sed -E 's#^git@github\.com:#https://github.com/#; s#\.git$##')
  n=$(git log origin/main --since=midnight --oneline 2>/dev/null | wc -l)
  printf '{"date": "%s", "today": %s, "url": "%s/commits/main"}\n' "$(date +%F)" "$n" "$url" > "$STATE/sync-status.json"
}
trap sync_status EXIT

overlay_up() { [ -z "${AUTOSYNC_NO_REVIEW:-}" ] && { [ -n "${AUTOSYNC_FAKE_OVERLAY:-}" ] || pgrep -f 'qs -p .*tutor/overlay\.qml' >/dev/null; }; }

put_review() {   # mode deadline held
  RV_ID=$rid RV_MODE=$1 RV_DEADLINE=$2 RV_HELD=$3 RV_WHY=$why RV_FILES=$files RV_N=$nfiles python3 -I -c '
import json, os
e = os.environ
json.dump({"id": e["RV_ID"], "mode": e["RV_MODE"], "deadline": int(e["RV_DEADLINE"]), "held": e["RV_HELD"] == "1",
           "why": e["RV_WHY"], "files": " ".join(e["RV_FILES"].split()), "count": int(e["RV_N"])},
          open(e["RV_OUT"] + ".tmp", "w"))
os.replace(e["RV_OUT"] + ".tmp", e["RV_OUT"])' 
}

review() {   # show the card; 0 = publish with $why, 1 = do not publish now
  local rid mode held=0 deadline act text
  rid=$(date +%s%N); export RV_OUT=$REVIEW
  rm -f "$DECISION"
  if [ -n "$why" ]; then mode=review; deadline=$(( $(date +%s) + REVIEW_SECS ))
  else mode=need; deadline=$(( $(date +%s) + HOLD_SECS ))
       printf '{"since": %s, "count": %s, "files": ""}\n' "$(date +%s)" "$nfiles" > "$HOLD"; fi
  put_review $mode $deadline $held
  while :; do
    if ! overlay_up; then   # nobody to show it to any more
      rm -f "$REVIEW"
      [ $mode = review ] && [ $held = 0 ] && return 0
      return 1
    fi
    if [ -s "$DECISION" ]; then
      act=$(RV_ID=$rid python3 -I -c 'import json,os,sys
d=json.load(open(sys.argv[1]))
print(d["action"] if d.get("id")==os.environ["RV_ID"] else "")' "$DECISION" 2>/dev/null)
      text=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("text",""))' "$DECISION" 2>/dev/null)
      rm -f "$DECISION"
      case "$act" in
        ok)   [ -n "$why" ] && break ;;
        hold) held=1; put_review $mode 0 1 ;;
        add)  if [ -n "$why" ]; then why=$(printf '%s\n(added by the user) %s' "$why" "$text"); else why="(given by the user) $text"; fi
              break ;;
      esac
    fi
    if [ $mode = need ] && [ -s "$PENDING" ] && grep -q '[^[:space:]]' "$PENDING"; then   # a reason arrived late
      why=$(grep -v '^[[:space:]]*$' "$PENDING"); mode=review
      [ $held = 1 ] && deadline=0 || deadline=$(( $(date +%s) + REVIEW_SECS ))
      put_review $mode $deadline $held
    fi
    if [ $held = 0 ] && [ "$(date +%s)" -ge "$deadline" ]; then
      [ $mode = need ] && why=$(infer_why)
      break
    fi
    sleep 0.3
  done
  rm -f "$REVIEW"
  return 0
}

infer_why() {   # one line from a model; falls back to a plain file list
  local out=""
  if [ -z "${AUTOSYNC_NO_MODEL:-}" ] && command -v claude >/dev/null; then
    out=$( { git status --porcelain | head -30; git diff HEAD --stat | tail -n 1; git diff HEAD | head -c 14000; } |
      timeout 90 claude -p --model haiku --tools "" --strict-mcp-config --setting-sources "" \
        "This is an uncommitted change to a voice-assistant program. Nobody recorded why it was made. Reply with ONE plain sentence, at most 200 characters, no markdown: what changed and the most likely purpose. Do not mention that you are guessing." 2>/dev/null |
      tr '\n' ' ' | cut -c1-240)
  fi
  [ -n "$out" ] && echo "(inferred) $out" || echo "(inferred, no model available) Changed: $(echo "$files" | tr '\n' ' ' | cut -c1-160)"
}

changes=$(git status --porcelain)
real=$(echo "$changes" | grep -v -E "$PENDING|$CHANGELOG" | grep .)
why=""
[ -s "$PENDING" ] && why=$(grep -v '^[[:space:]]*$' "$PENDING")

if [ -z "$real" ] && [ -n "$why" ] && [ -z "$(echo "$changes" | grep "$CHANGELOG")" ]; then
  :   # only a reason so far, written ahead of the edit it explains: keep it for that edit
elif [ -n "$changes" ]; then
  mkdir -p docs
  [ -f "$CHANGELOG" ] || printf '# Changelog\n\nEvery change with the reason behind it, newest last. See HISTORY.md for the story.\n' > "$CHANGELOG"

  files=$(echo "$real" | sed 's/^...//' | head -12)
  [ -n "$files" ] || files=$(echo "$changes" | sed 's/^...//' | head -12)   # only docs changed
  nfiles=$(echo "$files" | grep -c .)

  if [ -n "$real" ] && overlay_up; then
    review || { echo "autosync: not published (held, and the card is gone)" >&2
                printf '{"since": %s, "count": %s, "files": "held by you"}\n' "$(date +%s)" "$nfiles" > "$HOLD"; exit 0; }
  elif [ -z "$why" ] && [ -n "$real" ]; then
    now=$(date +%s)
    since=$(sed -n 's/.*"since": *\([0-9]*\).*/\1/p' "$HOLD" 2>/dev/null)
    if [ -z "$since" ]; then
      since=$now
      # wake up again when the hold runs out (nothing changes in the folder to trigger us)
      systemd-run --user --quiet --collect --on-active="$((HOLD_SECS + 5))" \
        --setenv=AUTOSYNC_HOLD_SECS="$HOLD_SECS" "$(readlink -f "$0")" 2>/dev/null || true
    fi
    if [ $((now - since)) -lt "$HOLD_SECS" ]; then
      printf '{"since": %s, "count": %s, "files": "%s"}\n' "$since" "$nfiles" \
        "$(echo "$files" | tr '\n' ' ' | tr -d '"\\' | cut -c1-200)" > "$HOLD"
      echo "autosync: holding $nfiles changed file(s): no reason given (./why \"...\")" >&2
      exit 0
    fi
    why=$(infer_why)
  fi
  echo '{"count": 0}' > "$HOLD"   # the file always exists, so the bar can watch it
  [ -n "$why" ] || why="Notes and changelog updated"
  subject=$(echo "$why" | head -1 | cut -c1-70)

  keep_pending=$(cat "$PENDING" 2>/dev/null); keep_log=$(cat "$CHANGELOG")
  {
    echo
    echo "## $(date '+%Y-%m-%d %H:%M')"
    echo "$why" | sed 's/^/- /'
    echo "  Files: $(echo "$files" | tr '\n' ' ')"
  } >> "$CHANGELOG"
  : > "$PENDING"

  msg=$(printf '%s\n\nWhy:\n%s\n\nFiles (%s):\n%s\n' "$subject" "$why" "$nfiles" "$files")
  git add -A
  if ! git commit -q -m "$msg"; then   # never lose a reason because a commit failed
    printf '%s\n' "$keep_log" > "$CHANGELOG"; printf '%s\n' "$keep_pending" > "$PENDING"
    echo "autosync: commit failed; reason kept" >&2
    exit 1
  fi
else
  echo '{"count": 0}' > "$HOLD"   # the file always exists, so the bar can watch it
fi

# Push if we are ahead of GitHub.
git fetch -q origin || exit 0   # offline: try again next time
if [ -n "$(git log origin/main..HEAD --oneline)" ]; then
  git pull -q --rebase origin main || { echo "autosync: rebase failed" >&2; exit 1; }
  git push -q origin HEAD:main || { echo "autosync: push failed" >&2; exit 1; }
fi
