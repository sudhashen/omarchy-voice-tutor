#!/usr/bin/env bash
# Live check (uses a little real Claude; not part of run.sh): talking over a working
# turn must interrupt Claude, not restart it, so it still knows what came before.
# Runs its own bridge on port 8099 with a throwaway folder; safe while the tutor is live.
set -u
cd "$(dirname "$0")/.."
T=$(mktemp -d /tmp/tutor-int.XXXXXX)
mkdir -p "$T/run" "$T/cwd"; echo closed > "$T/mic"
SHIM_PORT=8099 TUTOR_MODEL=haiku VOICE_RUN_DIR="$T/run" VOICE_CWD="$T/cwd" VOICE_TUTOR_PTT_FILE="$T/mic" \
  VOICE_USAGE_FILE="$T/usage.jsonl" python3 claude_shim.py > "$T/shim.log" 2>&1 &
SHIM=$!
trap 'kill $SHIM 2>/dev/null; pkill -P $SHIM 2>/dev/null; rm -rf "$T"' EXIT
for _ in $(seq 50); do curl -s -o /dev/null http://127.0.0.1:8099/v1/models && break; sleep 0.2; done
post() { curl -sN -m "$1" http://127.0.0.1:8099/v1/chat/completions -H 'Content-Type: application/json' \
  -d "{\"stream\":true,\"messages\":[{\"role\":\"user\",\"content\":\"$2\"}]}"; }
text() { python3 -c "
import sys,json
o=''
for l in sys.stdin:
    if l.startswith('data: {'):
        o+=json.loads(l[6:])['choices'][0]['delta'].get('content') or ''
print(o)"; }
echo "1) normal turn";      post 60 "Remember this code word for later: PINEAPPLE. Just say okay." | text
echo "2) talk over a long turn"; post 4 "Count from one to four hundred in words, slowly, all of them." >/dev/null; echo "   (hung up after 4s)"
echo "3) follow-up";        A=$(post 90 "What was the code word I gave you earlier?" | text); echo "$A"
echo "--- bridge log"; grep -E "interrupt|restart|claude started|turn done" "$T/shim.log"
starts=$(grep -c "claude started" "$T/shim.log")
if grep -q "interrupting the unfinished turn" "$T/shim.log" && [ "$starts" = 1 ] && echo "$A" | grep -qi pineapple; then
  echo "interrupt test ok"; else echo "interrupt test FAILED"; exit 1; fi
