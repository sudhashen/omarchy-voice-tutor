import os, sys, threading, time
mic = sys.argv[1]
os.environ["VOICE_TUTOR_PTT_FILE"] = mic
from speech_to_speech.STT.base_stt_handler import BaseSTTHandler
class Turns:
    latest = True
    def is_latest(self, t, r): return self.latest
class Item: turn_id, turn_revision, mode = "turn_1", 3, "final"
h = BaseSTTHandler.__new__(BaseSTTHandler)
h.speculative_turns = Turns(); h.stop_event = threading.Event()
def timed():
    t = time.perf_counter(); h._hold_while_push_to_talk_open(Item()); return time.perf_counter() - t
open(mic, "w").write("closed"); a = timed()
open(mic, "w").write("open"); threading.Timer(0.6, lambda: open(mic, "w").write("closed")).start(); b = timed()
open(mic, "w").write("open"); threading.Timer(0.4, lambda: setattr(h.speculative_turns, "latest", False)).start(); c = timed()
os.remove(mic); d = timed()
print(f"mic closed: {a:.2f}s (want ~0) | closes after 0.6s: {b:.2f}s | speech resumes after 0.4s: {c:.2f}s | no file: {d:.2f}s (want ~0)")
assert a < 0.05 and 0.55 < b < 0.8 and 0.35 < c < 0.6 and d < 0.05
print("hold test ok")
