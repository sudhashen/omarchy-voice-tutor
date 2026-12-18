#!/usr/bin/env bash
# Claude says one line, works silently on a step, then gives the result: while it works
# the badge must show "thinking" (not "ready"), and "ready" only after the final words.
say() { printf '%s\n' "$1"; sleep "$2"; }
say "EVENT: session.updated" 0.3
say "MIC: open" 0.2; say "SPEECH: started" 0.5; say "MIC: closed" 0.3
say "TRANSCRIPT: done chars=20" 0.3
say "ASSISTANT: <response started>" 0.3
say "PLAYBACK: active" 0.5; say "PLAYBACK: idle" 1.5     # the line before the step
say "PLAYBACK: active" 0.5                               # the result
say "ASSISTANT: <response completed>" 0.2; say "PLAYBACK: idle" 0.5
