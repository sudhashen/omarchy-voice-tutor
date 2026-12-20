#!/usr/bin/env bash
# Offline checks for the push-to-talk flow; safe to run while the tutor is live.
#   test_hold    the voice server waits for the mic to close before transcribing
#   test_states  the badge goes listening -> transcribing -> thinking -> speaking,
#                and "nothing heard" comes only from a real empty transcript;
#                a tap during a working turn never says "nothing heard"
set -e
cd "$(dirname "$0")"
T=$(mktemp -d /tmp/tutor-test.XXXXXX)
trap 'rm -rf "$T"' EXIT
../.venv/bin/python test_hold.py "$T/mic"
XDG_RUNTIME_DIR="$T/run" python3 test_states.py "$PWD/fake_client.sh"
# a tap while Claude works: badge shows "thinking" (never "nothing heard"), then the reply
XDG_RUNTIME_DIR="$T/run2" python3 test_states.py "$PWD/fake_client_retap.sh" \
  ready,listening,transcribing,thinking,listening,thinking,speaking,ready
# a line spoken before a step: badge returns to "thinking" while Claude works, not "ready"
XDG_RUNTIME_DIR="$T/run3" python3 test_states.py "$PWD/fake_client_pretool.sh" \
  ready,listening,transcribing,thinking,speaking,thinking,speaking,ready
# the voice server speaks a sentence as soon as a paragraph break follows it
../.venv/bin/python test_flush.py
# what runs freely, what asks, what needs a key press
python3 test_policy.py
