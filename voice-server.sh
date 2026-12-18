#!/usr/bin/env bash
# Keeps a voice server available on 127.0.0.1:8765 for as long as the tutor runs.
# Prefers the GPU workstation over Tailscale (transcription and voice about 100x faster,
# measured 2026-12-17); uses this laptop's CPU when the workstation cannot be reached.
#   VOICE_SERVER=local    never use the workstation
#   VOICE_HOST=user@host  workstation login (default dhashen@pop-os)
# Workstation mode is one SSH connection: it carries the audio (8765), lets the server
# reach the Claude bridge here (workstation 18080 -> laptop 8080), mirrors the microphone
# state, and is the server's lifeline: when it drops, the workstation stops its server.
# Nothing is opened to the network on either machine.
cd "$(dirname "$0")"
RUN_DIR="${XDG_RUNTIME_DIR:-/tmp}/voice-tutor"
HOST="${VOICE_HOST:-dhashen@pop-os}"
TTS="${TTS:-supertonic}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=4 -o ServerAliveInterval=5 -o ServerAliveCountMax=2)
say() { echo "[voice-server $(date '+%F %T')] $*"; }
mode() { printf '%s' "$1" > "$RUN_DIR/server"; }
LOCAL_PID=""

stop_local() { [[ -n $LOCAL_PID ]] && kill "$LOCAL_PID" 2>/dev/null; LOCAL_PID=""; }
trap 'stop_local; kill $(jobs -p) 2>/dev/null' EXIT

WHY=""   # why the last workstation check failed (logged)
workstation_ok() {
  if [[ ${VOICE_SERVER:-auto} == local ]]; then WHY="VOICE_SERVER=local"; return 1; fi
  WHY=$("${SSH[@]}" "$HOST" 'test -x ~/voice-tutor-server/session.sh' 2>&1) && return 0
  WHY=${WHY:-"~/voice-tutor-server/session.sh is missing on the workstation"}
  WHY=${WHY//$'\n'/ }
  return 1
}

run_workstation() {   # returns when the connection or the remote server ends
  stop_local
  while ss -ltn | grep -q ':8765 '; do sleep 0.3; done
  mode "workstation"
  say "using the workstation ($HOST)"
  # ssh runs in the foreground so its exit is noticed at once; the feeder is cleaned up after.
  "${SSH[@]}" -o ExitOnForwardFailure=yes \
      -L 8765:127.0.0.1:8765 -R 18080:127.0.0.1:8080 \
      "$HOST" "TTS=$TTS ~/voice-tutor-server/session.sh" >> s2s.log \
      2> >(while IFS= read -r l; do say "ssh: $l"; done) < <(
    cat "$RUN_DIR/mic" 2>/dev/null; echo
    inotifywait -m -q -e close_write -e moved_to --format %f "$RUN_DIR" 2>/dev/null |
      while IFS= read -r f; do
        case $f in
          mic)   cat "$RUN_DIR/mic" 2>/dev/null; echo ;;   # microphone opened / closed
          state) echo hb ;;                                # the tutor's once-a-second heartbeat
        esac
      done
  )
  local rc=$?
  pkill -f "inotifywait -m -q .*$RUN_DIR" 2>/dev/null
  say "workstation connection ended (ssh exit code $rc; 255 = connection lost)"
  AFTER_WORKSTATION=1
}

run_local() {         # this laptop's CPU, as before
  mode "laptop"
  say "using this laptop"
  .venv/bin/speech-to-speech serve \
    --llm_backend chat-completions --model_name claude-tutor \
    --responses_api_base_url http://127.0.0.1:8080/v1 --responses_api_api_key unused \
    --responses_api_stream --tts "$TTS" \
    --torch_num_threads 4 --no_enable_live_transcription >> s2s.log 2>&1 &
    # 4 CPU threads: ~2x faster speech-to-text than the default 1 (6+ is slower again).
    # No live transcription: nothing displays it, and it kept the recogniser busy while you talk.
  LOCAL_PID=$!
  # While on the laptop, look for the workstation once a minute (nothing can notify us when
  # a remote machine comes back) and switch to it when the tutor is idle.
  local watcher=""
  if [[ ${VOICE_SERVER:-auto} != local ]]; then
    ( while sleep 60; do
        kill -0 "$LOCAL_PID" 2>/dev/null || exit
        [[ $(cut -d' ' -f1 "$RUN_DIR/state" 2>/dev/null) == ready ]] || continue
        if workstation_ok; then
          say "workstation is reachable again: switching to it"
          kill "$LOCAL_PID"; exit
        fi
      done ) &
    watcher=$!
  fi
  wait "$LOCAL_PID"
  local rc=$?
  [[ -n $watcher ]] && kill "$watcher" 2>/dev/null
  say "laptop voice server ended (exit code $rc)"
  LOCAL_PID=""
}

AFTER_WORKSTATION=""
say "started (VOICE_SERVER=${VOICE_SERVER:-auto}, host $HOST)"
while [[ -d $RUN_DIR ]]; do
  # Right after a dropped workstation link (e.g. the laptop just woke and Tailscale is still
  # reconnecting) keep trying for a while before settling for the laptop.
  tries=2; [[ -n $AFTER_WORKSTATION ]] && tries=6
  AFTER_WORKSTATION=""
  ok=""
  for ((t = 1; t <= tries; t++)); do
    if workstation_ok; then ok=1; break; fi
    say "workstation not available (try $t of $tries): $WHY"
    [[ ${VOICE_SERVER:-auto} == local ]] && break
    ((t < tries)) && sleep 3
  done
  if [[ -n $ok ]]; then run_workstation; else run_local; fi
  sleep 2
done
say "tutor stopped: exiting"
