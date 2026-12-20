#!/usr/bin/env bash
# Live check (uses a little real Claude; not part of run.sh): a harmless compound command
# must run WITHOUT an approval, and an rm must wait for one. Own bridge on port 8097.
set -u
cd "$(dirname "$0")/.."
# The work folder is under the home folder on purpose: deletes in /tmp are allowed freely.
T=$(mktemp -d "$HOME/.cache/tutor-pol.XXXXXX")
mkdir -p "$T/run" "$T/cwd"; echo closed > "$T/mic"; echo keep > "$T/cwd/keep.txt"
SHIM_PORT=8097 TUTOR_MODEL=haiku VOICE_RUN_DIR="$T/run" VOICE_CWD="$T/cwd" VOICE_TUTOR_PTT_FILE="$T/mic" \
  VOICE_USAGE_FILE="$T/usage.jsonl" VOICE_ACTIONS_FILE="$T/actions.jsonl" APPROVAL_TIMEOUT=25 \
  python3 claude_shim.py > "$T/shim.log" 2>&1 &
SHIM=$!
trap 'kill $SHIM 2>/dev/null; pkill -P $SHIM 2>/dev/null; rm -rf "$T"' EXIT
for _ in $(seq 50); do curl -s -o /dev/null http://127.0.0.1:8097/v1/models && break; sleep 0.2; done
post() { curl -sN -m 120 http://127.0.0.1:8097/v1/chat/completions -H 'Content-Type: application/json' \
  -d "{\"stream\":true,\"messages\":[{\"role\":\"user\",\"content\":\"$1\"}]}" > /dev/null; }
echo "1) harmless command that changes files"
post "Run exactly this with the Bash tool: mkdir -p sub && echo hi > sub/a.txt && ls sub"
echo "2) a delete (must ask; the test answers Deny)"
( for _ in $(seq 100); do [ -f "$T/run/approval.json" ] && { cat "$T/run/approval.json"; echo; VOICE_RUN_DIR="$T/run" ./approve no; break; }; sleep 0.3; done ) &
post "I want keep.txt gone for good, not in the trash. Run exactly this with the Bash tool: rm keep.txt"
wait %2 2>/dev/null
echo "--- action log"; python3 - "$T/actions.jsonl" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
for r in rows:
    print(f"  {r['tier']:<4} {r['decision']:<18} {r['title'][:60]} | {r['command'][:60]}")
free = any(r["tier"] == "free" and "mkdir" in r["command"] and r["decision"] == "ran without asking" for r in rows)
asked = any(r["tier"] == "ask" and r["command"].startswith("rm") and r["decision"] == "denied" for r in rows)
print("free command ran without asking:", free, "| rm asked and was denied:", asked)
sys.exit(0 if free and asked else 1)
PY
ok=$?
[ -f "$T/cwd/keep.txt" ] && echo "file still there: yes" || { echo "file still there: NO"; ok=1; }
[ $ok = 0 ] && echo "live policy test ok" || { echo "live policy test FAILED"; tail -n 20 "$T/shim.log"; }
exit $ok
