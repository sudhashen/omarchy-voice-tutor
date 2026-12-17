#!/usr/bin/env bash
# Runs ON THE WORKSTATION, started by the laptop over SSH (see voice-server.sh).
# Starts the voice server on the graphics card and keeps it only while the laptop is
# connected: the laptop sends a line every second ("hb", or the microphone state
# "open"/"closed"). When the lines stop, the server is stopped and the card is freed.
cd "$(dirname "$0")"
RUN="${XDG_RUNTIME_DIR:-/tmp}/voice-tutor"
mkdir -p "$RUN"
mic() { printf '%s' "$1" > "$RUN/mic.tmp" && mv "$RUN/mic.tmp" "$RUN/mic"; }
mic closed
pkill -f 'voice-tutor-server/.venv/bin/speech-to-speech serve' 2>/dev/null && sleep 1
export VOICE_TUTOR_PTT_FILE="$RUN/mic"   # server waits for the mic to close before transcribing
export VOICE_TUTOR_TTS_GPU=1             # voice engine on the card
# The laptop's Claude bridge is reachable here on port 18080 through the SSH connection.
.venv/bin/speech-to-speech serve \
  --llm_backend chat-completions --model_name claude-tutor \
  --responses_api_base_url http://127.0.0.1:18080/v1 --responses_api_api_key unused \
  --responses_api_stream --tts "${TTS:-supertonic}" \
  --no_enable_live_transcription > server.log 2>&1 &
S=$!
tail -n +1 -F server.log 2>/dev/null &   # the laptop appends this to its s2s.log
L=$!
trap 'kill $S $L 2>/dev/null; mic closed' EXIT
while kill -0 $S 2>/dev/null && IFS= read -r -t 30 line; do
  case $line in open|closed) mic "$line" ;; esac
done
