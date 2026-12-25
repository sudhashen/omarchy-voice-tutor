#!/usr/bin/env python3
"""Run the voice client, track the tutor's state for the overlay, and beep on your turn.

State file: $XDG_RUNTIME_DIR/voice-tutor/state  ->  "<state> <unix-time> <state-since>"
  ready         waiting for you (tap Right Ctrl to talk)
  listening     mic open
  transcribing  you sent; your speech is being turned into text (long questions take a while)
  thinking      the words arrived; Claude is preparing the reply
  speaking      the tutor is talking
  nothing       the recogniser found no words
The third field is when the current state began, so the overlay can count seconds.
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
# Your own prompt sound goes in sounds-local/beep.wav (not published); else the built-in beep.
BEEP = os.path.join(HERE, "sounds-local", "beep.wav")
if not os.path.exists(BEEP):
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
        # After a tap during a working turn the file is older than the tap, yet Claude
        # is still on it (or about to be interrupted and handed the new words).
        return os.path.getmtime(WORKING_FILE) >= turn["opened"] - 1 or turn["retap"]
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


_print = print
talk_log = [None]   # talk.log, opened in main(); every line gets a date and time


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def print(*a, **k):   # run_talk.out: timestamp every line
    _print(stamp(), *a, **k)


def tlog(text):
    """One timestamped line in talk.log (client output and badge state changes)."""
    f = talk_log[0]
    if f:
        try:
            f.write(f"{stamp()} {text.rstrip()}\n"); f.flush()
        except (OSError, ValueError):
            pass


# Music: pause Spotify while the user talks to the tutor and resume it when the
# tutor is ready again. Only resumes if WE paused it, so it never starts music.
music_paused = [False]

def _spotify(cmd):
    try:
        return subprocess.run(["playerctl", "-p", "spotify", cmd], capture_output=True,
                              text=True, timeout=3).stdout.strip()
    except Exception:
        return ""

def music_pause():
    if not music_paused[0] and _spotify("status") == "Playing":
        _spotify("pause")
        music_paused[0] = True
        tlog("MUSIC: paused Spotify")

def music_resume():
    if music_paused[0]:
        music_paused[0] = False
        _spotify("play")
        tlog("MUSIC: resumed Spotify")


def write_state(new=None):
    """Update the overlay's state file. Called from the main loop and the heartbeat
    thread, so writes are serialised; a failed write must never stop the tutor."""
    with state_lock:
        if stopping.is_set():
            return
        if new and new != state[0]:
            tlog(f"STATE: {state[0]} -> {new}")
            state[0] = new
            state_since[0] = time.time()
            if new == "listening":
                threading.Thread(target=music_pause, daemon=True).start()
            elif new in ("ready", "nothing"):
                threading.Thread(target=music_resume, daemon=True).start()
        try:
            os.makedirs(RUN_DIR, exist_ok=True)
            tmp = f"{STATE_FILE}.{threading.get_ident()}.tmp"
            with open(tmp, "w") as f:
                f.write(f"{state[0]} {int(time.time())} {int(state_since[0])}")
            os.replace(tmp, STATE_FILE)
        except OSError as e:
            print(f"(overlay state write failed: {e})", flush=True)


NOTHING_CLIP = os.path.join(HERE, "nothing_heard.wav")
turn = {"heard": False, "replying": False,  # this push-to-talk turn: speech detected / reply begun
        "opened": 0.0, "spoke_for": 0.0,     # when the mic opened / how long it stayed open
        "retap": False}                      # mic opened while an earlier turn was still pending


def stuck_after():
    """Seconds in 'transcribing' before giving up. Whether words were found is normally
    reported by the voice client ("TRANSCRIPT: done chars=N"), never guessed from a
    timer: a guess once announced "didn't hear anything" in the middle of a long
    transcription. This is only a safety net for a voice server that has stopped
    answering. Speech-to-text on this CPU takes about 0.4s per second of speech, so
    allow five times that plus a minute."""
    return 60.0 + 2.0 * turn["spoke_for"]


def heartbeat():
    while True:
        waited = time.time() - state_since[0]
        if state[0] == "transcribing" and claude_working():
            # The bridge has this turn's words, so transcription is over even if the
            # voice client never reported it (seen 2026-12-17: server stopped sending
            # events). Show "thinking", and never say "nothing heard" while Claude works.
            write_state("thinking")
        elif state[0] == "transcribing" and waited > stuck_after():
            print("(no transcript from the voice server - giving up on this turn)", flush=True)
            nothing_heard()
        elif (state[0] == "thinking" and not turn["replying"] and not claude_working()
                and waited > 60):
            write_state("ready")  # words arrived but no reply ever started: last-resort fallback
        else:
            write_state()  # heartbeat; "thinking" simply stays while Claude works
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


TICK_OPEN = os.path.join(HERE, "tick_open.wav")   # mic opened: short rising tick
TICK_SEND = os.path.join(HERE, "tick_send.wav")   # sent: short falling tick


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
    music_resume()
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
    log = open(os.path.join(HERE, "talk.log"), "a")   # start.sh archives the previous run's log
    talk_log[0] = log
    tlog("--- client supervisor started")
    try:
        while not stopping.is_set():
            run_client(cmd, env, log)
            if stopping.is_set():
                break
            tlog("--- talk client ended; starting a fresh one")
            write_state("loading")  # not "ready" while there is no voice connection
            time.sleep(2)  # client ended (microphone lost, voice server switched): start a fresh one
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
    generating = False  # a reply is still being produced (Claude may be mid-task)
    try:
        for line in p.stdout:
            tlog(line)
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
                turn["retap"] = state[0] in ("transcribing", "thinking")
                turn["heard"], turn["replying"] = False, False
                turn["opened"], turn["spoke_for"] = time.time(), 0.0
                write_state("listening")
                play(TICK_OPEN)
            elif "SPEECH: started" in s:
                if state[0] == "listening":
                    turn["heard"] = True
                    turn["replying"] = False  # only a reply begun after the latest words counts
            elif "MIC: closed" in s:
                if turn["opened"]:
                    turn["spoke_for"] = time.time() - turn["opened"]
                if state[0] == "listening" and (turn["heard"] or turn["retap"]):
                    play(TICK_SEND)
                if state[0] == "listening":
                    if turn["heard"]:
                        write_state("transcribing")
                    elif turn["retap"]:
                        # The voice server sends no "speech started" for words added to a
                        # pending turn, so silence here proves nothing (2026-12-17: it said
                        # "nothing heard" while the server was transcribing). Claude is
                        # working either way: on the old request or, shortly, the new words.
                        write_state("thinking")
                    else:
                        nothing_heard()  # tapped to send without saying anything
            elif s.startswith("TRANSCRIPT: done"):
                # The recogniser has finished; this is the only place that decides
                # whether speech contained words.
                if state[0] == "transcribing":
                    if s.endswith("chars=0"):
                        nothing_heard()  # sound was detected but it held no words
                    else:
                        write_state("thinking")
            elif s.startswith("TRANSCRIPT: failed"):
                if state[0] == "transcribing":
                    nothing_heard()
            elif s.startswith("ASSISTANT: <response started>"):
                turn["replying"] = True
                generating = True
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
                    # A line spoken before a step ends while Claude is still working:
                    # that is "thinking", not "ready".
                    write_state("thinking" if generating else "ready")
            elif s.startswith("ASSISTANT: <response completed>"):
                completed = True
                generating = False
                if had_audio and not playing:  # audio already finished before generation ended
                    beep(DELAY)
                    completed = False
                    if state[0] in ("thinking", "speaking"):
                        write_state("ready")
            elif s.startswith("ASSISTANT: <response cancelled>"):
                completed = False
                generating = False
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
