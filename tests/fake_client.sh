#!/usr/bin/env bash
say() { printf '%s\n' "$1"; sleep "$2"; }
say "EVENT: session.updated" 0.3
say "MIC: open" 0.2; say "SPEECH: started" 1.2; say "MIC: closed" 2.5      # long transcription
say "TRANSCRIPT: done chars=42" 0.1; say "USER: hello there" 1.2            # then Claude thinks
say "ASSISTANT: <response started>" 1.0; say "PLAYBACK: active" 0.6
say "ASSISTANT: <response completed>" 0.2; say "PLAYBACK: idle" 0.8
say "MIC: open" 0.2; say "SPEECH: started" 0.4; say "MIC: closed" 1.0       # noise, no words
say "TRANSCRIPT: done chars=0" 1.0
