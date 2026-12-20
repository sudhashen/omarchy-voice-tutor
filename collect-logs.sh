#!/usr/bin/env bash
# Gather everything needed to troubleshoot the voice tutor into one dated folder:
#   ./collect-logs.sh        -> logs/bundle-<date-time>/
# Laptop logs (this run and the kept earlier runs), the tutor's live state, running
# processes, sleep/wake times, Tailscale status, and the workstation's logs and card state.
# Nothing leaves this machine. The logs contain what was said in tutor sessions.
cd "$(dirname "$0")"
RUN_DIR="${XDG_RUNTIME_DIR:-/tmp}/voice-tutor"
HOST="${VOICE_HOST:-dhashen@pop-os}"
OUT="logs/bundle-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT/current" "$OUT/earlier-runs" "$OUT/workstation"

cp -p shim.log talk.log run_talk.out s2s.log voice-server.log overlay.log toggle.log "$OUT/current/" 2>/dev/null
tail -n 200 usage.jsonl > "$OUT/current/usage-last200.jsonl" 2>/dev/null
tail -n 300 logs/actions.jsonl > "$OUT/current/actions-last300.jsonl" 2>/dev/null   # what the tutor did, and what it asked
for d in $(ls -1d logs/*/ 2>/dev/null | grep -v '/bundle-' | sort | tail -n 5); do
  cp -rp "$d" "$OUT/earlier-runs/"
done

{
  echo "collected: $(date '+%F %T')"
  echo; echo "== live state ($RUN_DIR)"
  for f in state server mic working status.json; do
    [[ -e $RUN_DIR/$f ]] && printf '%s: %s (changed %s)\n' "$f" "$(head -c 300 "$RUN_DIR/$f")" "$(date -r "$RUN_DIR/$f" '+%F %T')"
  done
  [[ -d $RUN_DIR ]] || echo "(tutor is not running)"
  echo; echo "== tutor processes"
  ps -eo pid,lstart,args | grep -E '[r]un_talk\.py|[s]peech-to-speech (serve|talk)|[c]laude_shim\.py|[v]oice-server\.sh|[q]s -p .*overlay\.qml|[s]sh .*voice-tutor-server|[c]laude .*stream-json' | cut -c1-220
  echo; echo "== ports (8080 bridge, 8765 voice server)"
  ss -ltnp 2>/dev/null | grep -E ':(8080|8765) '
  echo; echo "== sleep / wake, last 3 days"
  journalctl --no-pager -o short-iso -t systemd-sleep --since "3 days ago" 2>/dev/null | grep -E "Performing sleep|returned from sleep" | tail -n 20
  echo; echo "== tailscale"
  tailscale status 2>&1 | head -n 15
  echo; echo "== versions"
  claude --version 2>&1 | head -n 1
  git -C ../vendor/speech-to-speech/repo log -1 --format='voice server %h %ad' --date=short 2>/dev/null
  git log -1 --format='tutor %h %ad %s' --date=iso 2>/dev/null
} > "$OUT/summary.txt" 2>&1

if ssh -o BatchMode=yes -o ConnectTimeout=5 "$HOST" true 2>"$OUT/workstation/ssh-error.txt"; then
  rm -f "$OUT/workstation/ssh-error.txt"
  ssh -o BatchMode=yes -o ConnectTimeout=5 "$HOST" '
    cd ~/voice-tutor-server 2>/dev/null || { echo "not installed"; exit; }
    echo "== collected $(date "+%F %T")"; echo "== uptime"; uptime
    echo "== card"; nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv 2>&1
    nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv 2>&1
    echo "== voice server processes"; ps -eo pid,lstart,args | grep -E "[v]oice-tutor-server" | cut -c1-200
  ' > "$OUT/workstation/summary.txt" 2>&1
  scp -q -p -o BatchMode=yes "$HOST:voice-tutor-server/session.log" "$HOST:voice-tutor-server/server.log" "$OUT/workstation/" 2>/dev/null
  scp -q -p -r -o BatchMode=yes "$HOST:voice-tutor-server/logs" "$OUT/workstation/earlier" 2>/dev/null
else
  echo "workstation not reachable - see workstation/ssh-error.txt" >> "$OUT/summary.txt"
fi

ls -1d logs/bundle-*/ 2>/dev/null | sort | head -n -5 | xargs -r rm -rf   # keep the newest 5 bundles
echo "collected into $PWD/$OUT"
