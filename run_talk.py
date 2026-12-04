#!/usr/bin/env python3
"""Run the voice client, track the tutor's state for the overlay, and beep on your turn.

State file: $XDG_RUNTIME_DIR/voice-tutor/state  ->  "<state> <unix-time>"
  ready      waiting for you (tap Right Ctrl to talk)
  listening  mic open
  thinking   you sent; Claude is preparing the reply
  speaking   the tutor is talking
The file is rewritten every second as a heartbeat and removed on exit, so the
overlay disappears whenever this process is gone.

Modes (TALK_MODE): ptt (default, Right Ctrl tap-to-talk) | over (say "over").
Headphones: MIC_MODE=headphones enables voice barge-in via echo cancellation.
"""
import json
import os
import shutil
import signal
import subprocess
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BEEP = os.path.join(HERE, "beep.wav")
DELAY = float(os.environ.get("BEEP_DELAY", "0.3"))
PLAYER = shutil.which("pw-play") or shutil.which("paplay")
URL = os.environ.get("S2S_URL", "ws://127.0.0.1:8765/v1/realtime")
TALK_MODE = os.environ.get("TALK_MODE", "ptt")
RUN_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "voice-tutor")
STATE_FILE = os.path.join(RUN_DIR, "state")
MIC_FILE = os.path.join(RUN_DIR, "mic")
WORKING_FILE = os.path.join(RUN_DIR, "working")  # written by the Claude bridge while it works


def claude_working():
    """True if the bridge received this turn's words and Claude is still on it."""
    try:
        return os.path.getmtime(WORKING_FILE) >= turn["opened"] - 1
    except OSError:
        return False

# Speakers (default): mute the mic while the tutor talks - no self-interruption.
MIC_MODE = (["--echo-cancellation"] if os.environ.get("MIC_MODE") == "headphones"
            else ["--block-mic-during-playback"])

busy = threading.Lock()
state = ["loading"]
state_since = [time.time()]


state_lock = threading.Lock()
stopping = threading.Event()


def write_state(new=None):
    """Update the overlay's state file. Called from the main loop and the heartbeat
    thread, so writes are serialised; a failed write must never stop the tutor."""
    with state_lock:
        if stopping.is_set():
            return
        if new and new != state[0]:
            state[0] = new
            state_since[0] = time.time()
        try:
            os.makedirs(RUN_DIR, exist_ok=True)
            tmp = f"{STATE_FILE}.{threading.get_ident()}.tmp"
            with open(tmp, "w") as f:
                f.write(f"{state[0]} {int(time.time())}")
            os.replace(tmp, STATE_FILE)
        except OSError as e:
            print(f"(overlay state write failed: {e})", flush=True)


NOTHING_CLIP = os.path.join(HERE, "nothing_heard.wav")
turn = {"heard": False, "replying": False,  # this push-to-talk turn: speech detected / reply begun
        "opened": 0.0, "spoke_for": 0.0}     # when the mic opened / how long it stayed open


def patience():
    """Seconds to wait for a reply before deciding nothing was heard. Speech-to-text
    re-reads the whole question, so long questions need longer (about 0.12s per second
    of speech, sometimes twice); allow generously, with a floor of 8s."""
    return min(90.0, 8.0 + 0.5 * turn["spoke_for"])


def heartbeat():
    while True:
        # Words were heard but no reply ever started (e.g. noise the recogniser dropped).
        if state[0] == "thinking" and claude_working():
            write_state()  # words arrived; Claude is working (tools, search, approvals)
        elif (state[0] == "thinking" and not turn["replying"]
                and time.time() - state_since[0] > patience()):
            nothing_heard()
        elif state[0] == "thinking" and time.time() - state_since[0] > patience() + 40:
            write_state("ready")  # last-resort fallback
        else:
            write_state()
        time.sleep(1)


def play(path, delay=0.0):
    def run():
        time.sleep(delay)
        with busy:  # never overlap two sounds
            if PLAYER and os.path.exists(path):
                subprocess.run([PLAYER, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=run, daemon=True).start()


def beep(delay=0.0):
    play(BEEP, delay)


def nothing_heard():
    """Tell the learner nothing was caught, then go back to ready."""
    write_state("nothing")
    print("(nothing heard)", flush=True)
    play(NOTHING_CLIP if os.path.exists(NOTHING_CLIP) else BEEP)

    def back_to_ready():
        time.sleep(5)
        if state[0] == "nothing":  # unless they already tapped to try again
            write_state("ready")
    threading.Thread(target=back_to_ready, daemon=True).start()


def cleanup():
    for f in (STATE_FILE, MIC_FILE):
        try:
            os.remove(f)
        except OSError:
            pass
    try:
        os.rmdir(RUN_DIR)
    except OSError:
        pass


def has_mic_stream(pid):
    """True if process `pid` has an open microphone stream in PipeWire; None if unknown."""
    try:
        def pj(kind):
            out = subprocess.run(["pactl", "-f", "json", "list", kind],
                                 capture_output=True, text=True, timeout=5).stdout
            return json.loads(out or "[]")
        pids = {str(c["index"]): c["properties"].get("application.process.id") for c in pj("clients")}
        return any(pids.get(str(o.get("client"))) == str(pid) for o in pj("source-outputs"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def audio_watchdog(p, ready_evt):
    """A microphone unplugged mid-session (USB receiver dropping out) silently kills the
    client's audio while the process lives on. Notice, and end the client so main()
    starts a fresh one on whatever microphone is now the default."""
    ready_evt.wait()
    misses = 0
    while p.poll() is None and not stopping.is_set():
        time.sleep(3)
        ok = has_mic_stream(p.pid)
        misses = misses + 1 if ok is False else 0
        if misses >= 2:
            print("(microphone lost - reconnecting audio)", flush=True)
            write_state("loading")
            p.terminate()
            return


def _stop(*_):
    raise KeyboardInterrupt


def main():
    os.makedirs(RUN_DIR, exist_ok=True)
    env = dict(os.environ)
    if TALK_MODE == "ptt":
        with open(MIC_FILE, "w") as f:
            f.write("closed")
        env["VOICE_TUTOR_PTT_FILE"] = MIC_FILE
    write_state("loading")
    threading.Thread(target=heartbeat, daemon=True).start()
    signal.signal(signal.SIGTERM, _stop)

    cmd = [
        os.path.join(HERE, ".venv/bin/speech-to-speech"), "talk",
        "--url", URL, *MIC_MODE, "--log-transcripts", "--verbose",
    ]
    log = open(os.path.join(HERE, "talk.log"), "w")
    try:
        while not stopping.is_set():
            run_client(cmd, env, log)
            if stopping.is_set():
                break
            time.sleep(2)  # client ended (e.g. microphone lost): start a fresh one
    except KeyboardInterrupt:
        pass
    finally:
        with state_lock:
            stopping.set()
        cleanup()


def run_client(cmd, env, log):
    """Run one talk client until it exits; returns so main() can restart it."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
    ready_evt = threading.Event()
    threading.Thread(target=audio_watchdog, args=(p, ready_evt), daemon=True).start()

    ready = False
    completed = False   # reply fully generated
    playing = False     # speaker currently playing tutor audio
    had_audio = False   # this reply actually produced sound (silent turns get no beep)
    try:
        for line in p.stdout:
            log.write(line); log.flush()
            s = line.strip()
            if s.startswith(("USER:", "ASSISTANT:")) and "<" not in s[:14]:
                print(s, flush=True)
            if not ready and ("session.updated" in s or ("Ready" in s and "start speaking" in s)):
                ready = True
                ready_evt.set()
                hint = "tap Right Ctrl to talk" if TALK_MODE == "ptt" else "speak after the beep, end with 'over'"
                print(f"🎤 Ready - {hint}.", flush=True)
                write_state("ready")
                beep()
            elif "MIC: open" in s:
                turn["heard"], turn["replying"] = False, False
                turn["opened"], turn["spoke_for"] = time.time(), 0.0
                write_state("listening")
            elif "SPEECH: started" in s:
                if state[0] == "listening":
                    turn["heard"] = True
                    turn["replying"] = False  # only a reply begun after the latest words counts
            elif "MIC: closed" in s:
                if turn["opened"]:
                    turn["spoke_for"] = time.time() - turn["opened"]
                if state[0] == "listening":
                    if turn["heard"]:
                        write_state("thinking")
                    else:
                        nothing_heard()  # tapped to send without saying anything
            elif s.startswith("ASSISTANT: <response started>"):
                turn["replying"] = True
                completed, had_audio = False, False
                if state[0] != "listening":
                    write_state("thinking")
            elif "PLAYBACK: active" in s:
                playing, had_audio = True, True
                if state[0] != "listening":
                    write_state("speaking")
            elif "PLAYBACK: idle" in s:
                playing = False
                if completed and had_audio:   # last word of a finished reply just played
                    beep(DELAY)
                    completed = False
                if state[0] == "speaking":
                    write_state("ready")
            elif s.startswith("ASSISTANT: <response completed>"):
                completed = True
                if had_audio and not playing:  # audio already finished before generation ended
                    beep(DELAY)
                    completed = False
                    if state[0] in ("thinking", "speaking"):
                        write_state("ready")
            elif s.startswith("ASSISTANT: <response cancelled>"):
                completed = False
                if state[0] == "speaking":
                    write_state("ready")
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
