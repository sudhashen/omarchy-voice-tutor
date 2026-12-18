#!/usr/bin/env bash
# Start the voice tutor: overlay -> Claude bridge -> voice server -> talk client.
# Usage: ./start.sh            stop: ./stop.sh
#   TALK_MODE=over ./start.sh  say "over" instead of tapping Right Ctrl
#   TUTOR_MODEL=haiku ./start.sh
set -e
cd "$(dirname "$0")"
TTS="${TTS:-supertonic}"
export TUTOR_MODEL="${TUTOR_MODEL:-sonnet}"
export TALK_MODE="${TALK_MODE:-ptt}"
RUN_DIR="${XDG_RUNTIME_DIR:-/tmp}/voice-tutor"
mkdir -p "$RUN_DIR"
loading() { printf 'loading %s' "$(date +%s)" > "$RUN_DIR/state"; }
loading

# Logs are never wiped: before a part is started, its log from the previous run moves to
# logs/<when that run started>/ and the newest 10 runs are kept. ./collect-logs.sh bundles them.
STAMP=$(date +%Y%m%d-%H%M%S)
mkdir -p logs
PREV=$(cat logs/.current 2>/dev/null || echo "before-$STAMP")
echo "$STAMP" > logs/.current
keep() {
  local f
  for f; do
    if [[ -s $f ]]; then mkdir -p "logs/$PREV"; mv "$f" "logs/$PREV/"; fi
  done
  ls -1d logs/*/ 2>/dev/null | sort | head -n -10 | xargs -r rm -rf
  return 0
}

# Status overlay (quits by itself when the tutor's heartbeat stops).
if ! ps -eo args | grep -q '[q]s -p .*tutor/overlay.qml'; then
  keep overlay.log
  nohup qs -p "$PWD/overlay.qml" > overlay.log 2>&1 &
fi

# Push-to-talk: the bridge and the voice server both read the mic file (the server holds
# transcription until the mic closes), so export it whichever of them needs starting.
if [[ $TALK_MODE == ptt ]]; then export VOICE_TUTOR_PTT_FILE="$RUN_DIR/mic"; fi

if ! ss -ltn | grep -q ':8080 '; then
  keep shim.log
  nohup python3 claude_shim.py > shim.log 2>&1 &
  echo "bridge: starting (model=$TUTOR_MODEL, mode=$TALK_MODE)"
fi

# Voice server: on the GPU workstation when it is reachable, else on this laptop
# (voice-server.sh decides, and switches if the workstation connection drops).
if ! ps -eo args | grep -q '[v]oice-server\.sh'; then
  keep s2s.log voice-server.log
  nohup ./voice-server.sh > voice-server.log 2>&1 &
  echo "voice server: starting (tts=$TTS)..."
fi
until curl -s -o /dev/null -m 2 http://127.0.0.1:8765/; do loading; sleep 1; done
echo "voice server: on the $(cat "$RUN_DIR/server" 2>/dev/null || echo laptop)"
echo "voice server: ready"

keep talk.log run_talk.out
nohup python3 run_talk.py > run_talk.out 2>&1 &
if [[ $TALK_MODE == ptt ]]; then
  echo "client: started - tap Right Ctrl to talk, tap again to send"
else
  echo "client: started - speak after the beep, end with 'over'"
fi
