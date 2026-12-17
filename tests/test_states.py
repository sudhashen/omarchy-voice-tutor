import os, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import run_talk as r
r.PLAYER = None
r.audio_watchdog = lambda p, e: None   # the fake client has no microphone
seen = []
def sample():
    last = None
    while True:
        try: parts = open(r.STATE_FILE).read().split()
        except OSError: parts = []
        if parts and parts[0] != last:
            last = parts[0]; seen.append(last); assert len(parts) == 3, parts
        time.sleep(0.02)
threading.Thread(target=sample, daemon=True).start()
threading.Thread(target=r.heartbeat, daemon=True).start()
r.write_state("loading")
r.run_client([sys.argv[1]], dict(os.environ), open(os.devnull, "w"))
time.sleep(0.3)
print(" -> ".join(seen))
seen = [s for s in seen if s != "loading"]   # the start-up state can pass before the first sample
want = sys.argv[2].split(",") if len(sys.argv) > 2 else [
    "ready", "listening", "transcribing", "thinking", "speaking", "ready", "listening", "transcribing", "nothing"]
assert seen == want, want
print("state test ok")
