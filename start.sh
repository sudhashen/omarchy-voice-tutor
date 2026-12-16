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

# Status overlay (quits by itself when the tutor's heartbeat stops).
if ! ps -eo args | grep -q '[q]s -p .*tutor/overlay.qml'; then
  nohup qs -p "$PWD/overlay.qml" > overlay.log 2>&1 &
fi

# Push-to-talk: the bridge and the voice server both read the mic file (the server holds
# transcription until the mic closes), so export it whichever of them needs starting.
if [[ $TALK_MODE == ptt ]]; then export VOICE_TUTOR_PTT_FILE="$RUN_DIR/mic"; fi

if ! ss -ltn | grep -q ':8080 '; then
  nohup python3 claude_shim.py > shim.log 2>&1 &
  echo "bridge: starting (model=$TUTOR_MODEL, mode=$TALK_MODE)"
fi

if ! ss -ltn | grep -q ':8765 '; then
  nohup .venv/bin/speech-to-speech serve \
    --llm_backend chat-completions --model_name claude-tutor \
    --responses_api_base_url http://127.0.0.1:8080/v1 --responses_api_api_key unused \
    --responses_api_stream --tts "$TTS" \
    --torch_num_threads 4 --no_enable_live_transcription > s2s.log 2>&1 &
    # 4 CPU threads: ~2x faster speech-to-text than the default 1 (6+ is slower again).
    # No live transcription: nothing displays it, and it kept the recogniser busy while you talk.
  echo "voice server: loading models (tts=$TTS)..."
  until ss -ltn | grep -q ':8765 '; do loading; sleep 1; done
fi
echo "voice server: ready"

nohup python3 run_talk.py > run_talk.out 2>&1 &
if [[ $TALK_MODE == ptt ]]; then
  echo "client: started - tap Right Ctrl to talk, tap again to send"
else
  echo "client: started - speak after the beep, end with 'over'"
fi
