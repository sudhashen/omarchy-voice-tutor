#!/usr/bin/env bash
# Live check (uses a little real Claude; not part of run.sh): a line Claude says before a
# step must be released for speaking when the step starts (the bridge sends a paragraph
# break), not together with the result. Own bridge on port 8098; safe while the tutor is live.
set -u
cd "$(dirname "$0")/.."
T=$(mktemp -d /tmp/tutor-pre.XXXXXX)
mkdir -p "$T/run" "$T/cwd"; echo closed > "$T/mic"
SHIM_PORT=8098 TUTOR_MODEL=haiku VOICE_RUN_DIR="$T/run" VOICE_CWD="$T/cwd" VOICE_TUTOR_PTT_FILE="$T/mic" \
  VOICE_USAGE_FILE="$T/usage.jsonl" python3 claude_shim.py > "$T/shim.log" 2>&1 &
SHIM=$!
trap 'kill $SHIM 2>/dev/null; pkill -P $SHIM 2>/dev/null; rm -rf "$T"' EXIT
for _ in $(seq 50); do curl -s -o /dev/null http://127.0.0.1:8098/v1/models && break; sleep 0.2; done
curl -sN -m 120 http://127.0.0.1:8098/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"stream":true,"messages":[{"role":"user","content":"First say exactly: Checking the clock now. Then use the Bash tool to run: sleep 6; date. Then tell me the time in one sentence."}]}' |
python3 -u -c "
import sys, json, time
t0 = time.time(); brk = None; last = None; out = ''
for l in sys.stdin:
    if not l.startswith('data: {'): continue
    c = json.loads(l[6:])['choices'][0]['delta'].get('content') or ''
    if not c: continue
    now = time.time() - t0
    if c == '\n\n' and brk is None: brk = now
    last = now; out += c
print(repr(out))
print(f'paragraph break after {brk and round(brk,1)} s, reply finished after {last and round(last,1)} s')
ok = brk is not None and last - brk >= 4
print('pre-step line test ok' if ok else 'pre-step line test FAILED')
sys.exit(0 if ok else 1)
"
