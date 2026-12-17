#!/usr/bin/env bash
# A tap during a working turn: the client reports no speech for it, yet nothing was missed.
say() { printf '%s\n' "$1"; sleep "$2"; }
W="$XDG_RUNTIME_DIR/voice-tutor/working"
say "EVENT: session.updated" 0.3
say "MIC: open" 0.2; say "SPEECH: started" 0.5; say "MIC: closed" 0.5
date +%s.%N > "$W"; sleep 1.5                        # bridge has the words; no transcript event comes
say "MIC: open" 0.4; say "MIC: closed" 1.5           # learner taps and talks over the work
say "ASSISTANT: <response started>" 0.5; say "PLAYBACK: active" 0.5
say "ASSISTANT: <response completed>" 0.2; say "PLAYBACK: idle" 0.5
rm -f "$W"
