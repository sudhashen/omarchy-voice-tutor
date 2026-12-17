#!/usr/bin/env bash
# Stop every voice tutor process (the overlay disappears with them).
for p in $(ps -eo pid,args | grep -E '[r]un_talk\.py|[s]peech-to-speech (serve|talk)|[c]laude_shim\.py|[v]oice-server\.sh|voice-tutor-server/[s]ession\.sh|[i]notifywait -m -q .*voice-tutor|[q]s -p .*tutor/overlay\.qml' | awk '{print $1}'); do
  kill "$p" 2>/dev/null
done
sleep 1
rm -rf "${XDG_RUNTIME_DIR:-/tmp}/voice-tutor"
echo "stopped"
