#!/usr/bin/env bash
# Offline checks for the push-to-talk flow; safe to run while the tutor is live.
#   test_hold    the voice server waits for the mic to close before transcribing
#   test_states  the badge goes listening -> transcribing -> thinking -> speaking,
#                and "nothing heard" comes only from a real empty transcript
set -e
cd "$(dirname "$0")"
T=$(mktemp -d /tmp/tutor-test.XXXXXX)
trap 'rm -rf "$T"' EXIT
../.venv/bin/python test_hold.py "$T/mic"
XDG_RUNTIME_DIR="$T/run" python3 test_states.py "$PWD/fake_client.sh"
