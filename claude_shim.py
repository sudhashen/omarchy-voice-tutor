#!/usr/bin/env python3
"""OpenAI-compatible /v1/chat/completions shim backed by a persistent `claude` CLI process.

Uses your logged-in Claude Code (Max plan) - no API key. One long-lived claude
process keeps the lesson in memory, so only the newest user message is forwarded.

Robustness: a reader thread feeds a queue; interrupted (barge-in) turns are
tracked and skipped; a stuck/dead process is restarted with the lesson history
re-seeded, and requests never block forever.
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("SHIM_PORT", "8080"))
MODEL = os.environ.get("TUTOR_MODEL", "sonnet").lower()
FIRST_TOKEN_TIMEOUT = float(os.environ.get("FIRST_TOKEN_TIMEOUT", "40"))
HERE = os.path.dirname(os.path.abspath(__file__))
# One companion that teaches or acts depending on what is asked (no modes to pick).
# Claude Code keeps memory and transcripts per working folder; ~/claude is shared with the
# user's terminal Claude Code. (VOICE_CWD lets tests use a throwaway folder.)
WORK_DIR = os.environ.get("VOICE_CWD") or os.path.expanduser("~/claude")
PROJECT_DIR = os.path.join(os.path.expanduser("~/.claude/projects"), WORK_DIR.replace("/", "-"))
MEMORY_DIR = os.path.join(PROJECT_DIR, "memory")
CHEATSHEET = os.path.expanduser("~/.local/share/cheatsheet/cheatsheet.txt")  # workspace 5 widget
os.makedirs(MEMORY_DIR, exist_ok=True)
PROMPT = (open(os.path.join(HERE, "voice_prompt.md")).read()
          .replace("{MEMORY_DIR}", MEMORY_DIR).replace("{CHEATSHEET}", CHEATSHEET).replace("{TRANSCRIPTS}", PROJECT_DIR)
          .replace("{TUTOR_DIR}", HERE))
RUN_DIR = os.environ.get("VOICE_RUN_DIR") or os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "voice-tutor")
APPROVAL_REQ = os.path.join(RUN_DIR, "approval.json")
APPROVAL_DEC = os.path.join(RUN_DIR, "approval.decision")
# Per-run copy (in RUN_DIR), so separate bridges never overwrite each other's approval wiring.
os.makedirs(RUN_DIR, exist_ok=True)
MCP_CONFIG = os.path.join(RUN_DIR, "mcp_approval.json")
with open(MCP_CONFIG, "w") as _f:
    json.dump({"mcpServers": {"voice": {"command": sys.executable,
                                         "args": [os.path.join(HERE, "approval_mcp.py")],
                                         "env": {"XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", "/tmp"),
                                                 "VOICE_RUN_DIR": RUN_DIR}}}}, _f)


def bindings_summary():
    """The learner's complete, resolved key bindings (user overrides + Omarchy defaults,
    including ones generated in loops such as workspace keys), from Omarchy itself.
    Built at start-up so Claude never searches config files for them."""
    try:
        out = subprocess.run(["omarchy", "menu", "keybindings", "--print"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    lines = [re.sub(r"\s{2,}", " ", l).strip() for l in out.splitlines() if l.strip()]
    return "\n".join(lines)


BINDINGS = bindings_summary()
if BINDINGS:
    PROMPT += ("\n\n## The user's complete key bindings (from `omarchy menu keybindings --print` at start-up)\n"
               "This list is complete and current. Answer binding questions from it; never search files for bindings.\n\n"
               + BINDINGS)

TOOLS = "Read,Grep,Glob,Bash,Edit,Write,WebFetch,WebSearch"
# Models the tutor can switch to by voice ("switch to Opus"). On the strongest ones the
# expert helper is left out: there is nothing stronger to hand work to.
MODELS = {"haiku": "Haiku", "sonnet": "Sonnet", "opus": "Opus", "fable": "Fable"}
STRONG_MODELS = {"opus", "fable"}
EXPERT_MODEL = os.environ.get("TUTOR_EXPERT_MODEL", "opus")
EXPERT = {
    "description": ("Expert helper on a stronger model, for hard tasks: diagnosing why something "
                    "is broken, changes across several files, unfamiliar multi-step setups, or after "
                    "a first attempt failed. Give it the full context; it sees nothing else."),
    "prompt": ("You are the expert helper of a voice tutor on an Omarchy (Arch Linux + Hyprland) desktop. "
               "The tutor handed you a hard task. Work it out carefully and check your results. "
               "Most commands and file edits run without asking and are shown to the user on a card, so give "
               "every Bash call a plain-language description of what it does and why. Changed files are backed "
               "up automatically. Deleting with rm, secrets, ssh, sending data out, git push and software installs "
               "wait for the user's OK; delete with `gio trash` instead of rm. Never use sudo unless the task says "
               "they asked for it. "
               "Before changing any file in ~/claude/tutor, run `~/claude/tutor/why \"<one plain sentence saying "
               "why>\"` first; its sync will not publish a change without a reason. "
               "You cannot talk to the user. Finish with a short plain-English report for the tutor: "
               "what you found, what you changed and why, whether it worked, and anything the user "
               "still needs to do."),
    "model": EXPERT_MODEL,
    "tools": TOOLS.split(","),
}


def has_helper(model):
    return model not in STRONG_MODELS and model != EXPERT_MODEL


def build_cmd(model):
    helper = has_helper(model)
    return [
        "claude", "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--include-partial-messages",
        "--verbose",
        "--model", model,
        "--system-prompt", PROMPT,
        # --tools (not --allowedTools) removes every other tool and MCP definition from the
        # context: measured 22.9k -> 4.0k tokens per turn.
        "--tools", TOOLS + (",Agent" if helper else ""),
        # Harmless look-only actions run without asking...
        "--allowedTools", "Read", "Grep", "Glob", "WebSearch", *(["Agent"] if helper else []),
        # Saving memory notes never needs an approval card (memory folder only).
        f"Edit(/{MEMORY_DIR}/**)", f"Write(/{MEMORY_DIR}/**)",
        # ...and neither does adding what they learned to the cheat sheet widget.
        f"Edit(/{CHEATSHEET})", f"Read(/{CHEATSHEET})",
        # Read-only commands never need approval (a search must not block the conversation).
        "Bash(ls:*)", "Bash(pwd)", "Bash(which:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)",
        "Bash(grep:*)", "Bash(rg:*)", "Bash(wc:*)", "Bash(file:*)", "Bash(stat:*)", "Bash(du:*)",
        "Bash(df:*)", "Bash(uname:*)", "Bash(date)", "Bash(whoami)", "Bash(ps:*)", "Bash(free:*)",
        "Bash(hyprctl clients:*)", "Bash(hyprctl activewindow:*)", "Bash(hyprctl monitors:*)",
        "Bash(hyprctl workspaces:*)", "Bash(hyprctl version)", "Bash(omarchy version)",
        "Bash(omarchy menu keybindings --print)", "Bash(pacman -Q:*)", "Bash(systemctl --user status:*)",
        f"Bash(python3 {HERE}/activity/summarize.py:*)",  # read-only activity report
        # ...everything else is put to the user through the overlay / voice.
        "--strict-mcp-config", "--mcp-config", MCP_CONFIG,
        "--permission-prompt-tool", "mcp__voice__approve",
        # The "expert" helper: a stronger model the tutor hands hard tasks to (see voice_prompt.md).
        *(["--agents", json.dumps({"expert": EXPERT})] if helper else []),
        # Sessions are saved as normal Claude Code transcripts (searchable history of every
        # conversation, command and file change); kept per cleanupPeriodDays in settings.
    ]

lock = threading.Lock()
suspended = None       # a reply paused by a hang-up, kept so an approval answer can resume it
proc = None
events = None          # queue of parsed stdout events for the current proc
pending_results = 0    # turns sent whose "result" has not been consumed yet
history = []           # [(user, assistant)] kept so a restart can re-seed context
needs_seed = False
ctx_saved_level = 0    # highest context-fill threshold (percent) already prompted for a handoff save
CTX_SAVE_LEVELS = (70, 85)
interrupt_note = ""   # tells claude how much of an interrupted reply the learner heard


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "[shim]", *a, file=sys.stderr, flush=True)


# --- token usage logging ----------------------------------------------------------
# One JSON line per Claude turn in usage.jsonl, plus a running session total in the
# log. cost_usd is the API list-price equivalent: a yardstick, not a Max-plan charge.
USAGE_FILE = os.environ.get("VOICE_USAGE_FILE") or os.path.join(HERE, "usage.jsonl")
SESSION_ID = time.strftime("%Y%m%d-%H%M%S")
session_totals = {"turns": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "cost_usd": 0.0}
_last_cum_cost = 0.0  # result.total_cost_usd may be cumulative for the process; track deltas


def record_usage(ev, utterance=""):
    global _last_cum_cost
    u = ev.get("usage") or {}
    turn = {
        "input": u.get("input_tokens", 0) or 0,
        "output": u.get("output_tokens", 0) or 0,
        "cache_write": u.get("cache_creation_input_tokens", 0) or 0,
        "cache_read": u.get("cache_read_input_tokens", 0) or 0,
    }
    cum = float(ev.get("total_cost_usd") or 0.0)
    cost = cum - _last_cum_cost if cum >= _last_cum_cost else cum  # reset after a restart
    _last_cum_cost = cum
    session_totals["turns"] += 1
    for k, v in turn.items():
        session_totals[k] += v
    session_totals["cost_usd"] += cost
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": SESSION_ID, "model": MODEL,
           **turn, "cost_usd": round(cost, 5), "said": utterance[-120:]}
    with open(USAGE_FILE, "a") as f:
        f.write(json.dumps(row) + "\n")
    st = session_totals
    log(f"tokens this turn: out={turn['output']} in={turn['input']} cache_w={turn['cache_write']} "
        f"cache_r={turn['cache_read']} (~${cost:.4f}) | session: {st['turns']} turns, "
        f"out={st['output']:,} cache_r={st['cache_read']:,} cache_w={st['cache_write']:,} ~${st['cost_usd']:.3f}")


def start_restart_cost_reset():
    global _last_cum_cost
    _last_cum_cost = 0.0


# --- "over" turn-taking -------------------------------------------------------
# With OVER_MODE on, speech is held until the learner ends with the word "over".
# Fragments get a silent reply, so pausing to think never triggers the tutor.
OVER_MODE = os.environ.get("OVER_MODE", "1") == "1"
OVER_RE = re.compile(r"[\s,.;:!?-]*\bover(\s+and\s+out)?[\s.!?]*$", re.I)
pending_speech = []


def collect_turn(text):
    """Return the full utterance once the learner says "over", else None."""
    if not OVER_MODE:
        return text
    pending_speech.append(text.strip())
    if not OVER_RE.search(text):
        log(f"holding fragment (no 'over' yet): {text!r}")
        return None
    full = " ".join(pending_speech)
    pending_speech.clear()
    return OVER_RE.sub("", full).strip() or "(The learner said only 'over' - continue the lesson.)"


# --- push-to-talk turn-taking -----------------------------------------------------
# With VOICE_TUTOR_PTT_FILE set, a turn ends when the learner taps to send (the file
# says "closed"). Pauses mid-turn split speech into several pieces; each request
# waits while the mic is open, and only the newest one goes to Claude with every
# piece joined, so a turn is always exactly one Claude call.
PTT_FILE = os.environ.get("VOICE_TUTOR_PTT_FILE")
if PTT_FILE:
    OVER_MODE = False
_ptt_lock = threading.Lock()
_ptt_latest = [0]


def mic_is_open():
    try:
        with open(PTT_FILE) as f:
            return f.read().strip() == "open"
    except OSError:
        return False


def collect_ptt_turn(text):
    with _ptt_lock:
        pending_speech.append(text.strip())
        _ptt_latest[0] += 1
        me = _ptt_latest[0]
    while mic_is_open():
        time.sleep(0.1)
    time.sleep(0.15)  # let a final piece that is still being transcribed arrive
    with _ptt_lock:
        if _ptt_latest[0] != me:
            return None
        full = " ".join(p for p in pending_speech if p)
        pending_speech.clear()
    log(f"push-to-talk turn: {full!r}")
    return OVER_RE.sub("", full).strip() or "(The learner tapped send without words - continue the lesson.)"


# --- desktop activity from Hyprland ---------------------------------------------
# Reads Hyprland's event socket so the tutor can check what the learner actually
# did (window opened, workspace switched, menu shown). Records effects only:
# no keystrokes and no window titles, so typed text and page titles never leave here.
desktop_events = []
desktop_lock = threading.Lock()


def _describe(name, data):
    p = data.split(",")
    if name == "openwindow" and len(p) >= 3:
        return f"opened a {p[2] or 'unknown'} window on workspace {p[1]}"
    if name == "closewindow":
        return "closed a window"
    if name == "workspacev2" and len(p) >= 2:
        return f"switched to workspace {p[1]}"
    if name == "movewindowv2" and len(p) >= 3:
        return f"moved a window to workspace {p[2]}"
    if name == "openlayer":
        return f"opened the {data} overlay (menu/launcher)"
    if name == "closelayer":
        return f"closed the {data} overlay"
    if name == "fullscreen":
        return "made a window fullscreen" if data == "1" else "left fullscreen"
    if name == "changefloatingmode" and len(p) >= 2:
        return "made a window floating" if p[1] == "1" else "made a window tiled"
    if name == "activewindow" and p[0]:
        return f"focused {p[0]}"
    return None


def _watch_desktop():
    import socket
    sock_path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr",
                             os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")
    while True:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(sock_path)
            log("watching desktop activity")
            buf = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    name, _, data = line.decode(errors="replace").partition(">>")
                    desc = _describe(name, data)
                    if desc:
                        with desktop_lock:
                            if not desktop_events or desktop_events[-1][1] != desc:
                                desktop_events.append((time.time(), desc))
                            del desktop_events[:-40]
        except OSError as e:
            log(f"desktop watcher unavailable ({e}); retrying in 10s")
        time.sleep(10)


def take_desktop_activity():
    """Activity since the last turn, oldest first, as one line for Claude."""
    with desktop_lock:
        items = list(desktop_events)
        desktop_events.clear()
    if not items:
        return "(Desktop activity since your last reply: none.)\n"
    t0 = items[0][0]
    steps = "; ".join(f"+{t - t0:.0f}s {d}" for t, d in items[-15:])
    return f"(Desktop activity since your last reply: {steps}.)\n"


def _reader(p, q):
    for line in p.stdout:
        try:
            q.put(json.loads(line))
        except ValueError:
            pass
    q.put({"type": "__eof__"})


def start():
    global proc, events, pending_results, needs_seed, ctx_saved_level
    if proc is not None and proc.poll() is None:
        proc.kill()
    proc = subprocess.Popen(
        build_cmd(MODEL), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        # Run in ~/claude so voice and the terminal Claude Code share one project memory
        # (~/.claude/projects/<folder>/memory). Tests can point this elsewhere.
        text=True, bufsize=1, cwd=WORK_DIR,
        # Approval requests wait on a human: give the MCP tool call up to 10 minutes.
        # Helpers run in the foreground, so their answer arrives within the same turn.
        env={**os.environ, "MCP_TOOL_TIMEOUT": "600000", "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
             # sudo -A asks for the password on the overlay (./askpass); Claude never sees it.
             "SUDO_ASKPASS": os.path.join(HERE, "askpass"), "VOICE_RUN_DIR": RUN_DIR},
    )
    events = queue.Queue()
    threading.Thread(target=_reader, args=(proc, events), daemon=True).start()
    pending_results = 0
    start_restart_cost_reset()
    needs_seed = bool(history)
    ctx_saved_level = 0
    log(f"claude started (model={MODEL}, reseed={needs_seed})")


def _interrupt():
    """Ask Claude to stop the turn it is on. The session lives on, so everything it has
    read, run and changed so far stays in its context (checked 2026-12-17: the result
    arrives at once, and an interrupt sent to an idle Claude does nothing)."""
    try:
        proc.stdin.write(json.dumps({"type": "control_request", "request_id": "int-" + uuid.uuid4().hex[:8],
                                     "request": {"subtype": "interrupt"}}) + "\n")
        proc.stdin.flush()
        return True
    except (OSError, ValueError):
        return False


def _discard_stale():
    """End an earlier turn the learner talked over. Claude is interrupted, not restarted:
    a restart threw away minutes of work and all but a short recap of the lesson
    (2026-12-17). Returns True if a turn was cut short and Claude kept its context.
    Restarting is only the fallback for a Claude that does not answer the interrupt."""
    global pending_results
    if pending_results <= 0:
        return False
    sent = _interrupt()
    log("interrupting the unfinished turn (claude keeps its context)" if sent
        else "could not send an interrupt to claude")
    deadline = time.time() + (20 if sent else 2)
    while pending_results > 0:
        try:
            ev = events.get(timeout=max(0.1, deadline - time.time()))
        except queue.Empty:
            ev = None
        if ev is None or ev.get("type") == "__eof__" or time.time() > deadline:
            log("stale turn did not finish; restarting claude")
            start()
            return False
        update_status(ev)
        if ev.get("type") == "result":
            pending_results -= 1
            record_usage(ev, utterance="(interrupted turn)")
    return True


def ask(text):
    """Yield text deltas for one user turn."""
    global pending_results, needs_seed, interrupt_note, ctx_saved_level
    if proc is None or proc.poll() is not None:
        start()
    kept = _discard_stale()

    prompt = text
    if kept:
        # Talked over mid-work: say so plainly, or Claude may redo or silently drop the job.
        heard = history[-1][1][:200] if history else ""
        prompt = ("(The learner tapped to speak while you were still working, so that turn was stopped "
                  "before you finished. Nothing is lost: what you read, ran and changed is still in this "
                  f"conversation. Of your reply they heard only: \"{heard}\". Listen to what they say now. "
                  "If it adds to or asks about the task, answer briefly and then carry on with the unfinished "
                  "work without redoing finished steps. If they want you to stop or do something else, do "
                  "that instead. Learner says: )" + prompt)
        interrupt_note = ""
    elif interrupt_note:
        prompt = interrupt_note + prompt
        interrupt_note = ""
    if needs_seed:
        recap = "\n".join(f"Learner: {u}\nYou: {a}" for u, a in history[-8:])
        prompt = f"(Lesson so far, for context only:\n{recap}\n)\n{prompt}"
        needs_seed = False

    # Context-fill guard: at 70% and 85% full, tell Claude to save a handoff note to memory.
    try:
        used, size = status.get("ctx") or 0, status.get("ctx_size") or 0
        pct = 100 * used / size if size else 0
        hit = [l for l in CTX_SAVE_LEVELS if pct >= l and l > ctx_saved_level]
        if hit:
            ctx_saved_level = max(hit)
            prompt = (f"(System: your context is about {round(pct)}% full and may be trimmed soon. "
                      "Before answering, silently save a handoff note to your memory folder: what you and "
                      "the learner are doing right now, decisions made, pending steps, and anything learned "
                      "or changed this session. Update an existing note rather than duplicating, and keep "
                      "the MEMORY.md index current. Do not mention this to the learner.)\n" + prompt)
            log(f"context {pct:.0f}% full: asked claude to save a handoff note")
    except Exception as e:
        log(f"context guard error: {e}")

    log(f"to claude: {prompt[:220]!r}")
    notes_reset()
    _set_working(True)  # tells the overlay/watchdog: words received, Claude is on it
    proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
    proc.stdin.flush()
    pending_results += 1

    spoken = []
    finished = False
    got_delta = False
    splitter = NoteSplitter()
    helpers = set()  # tool_use ids of expert hand-offs still running
    t0 = time.time()
    last_activity = time.time()
    try:
        while True:
            limit = 900 if helpers else FIRST_TOKEN_TIMEOUT if not got_delta else 60
            try:
                ev = events.get(timeout=0.5)
            except queue.Empty:
                if approval_pending() or askpass_pending():
                    last_activity = time.time()  # waiting on the user, not on Claude
                elif time.time() - last_activity > limit:
                    log("timeout waiting for claude; restarting")
                    start()
                    return
                yield None  # heartbeat: lets the HTTP handler notice a dropped connection
                continue
            last_activity = time.time()
            t = ev.get("type")
            update_status(ev)
            if t == "__eof__":
                log("claude exited; will restart next turn")
                return
            sub = ev.get("parent_tool_use_id")  # set on the helper's own events
            if t == "stream_event" and not sub:
                inner = ev.get("event", {})
                if (inner.get("type") == "content_block_start"
                        and inner.get("content_block", {}).get("type") == "tool_use"
                        and spoken and not spoken[-1].endswith("\n\n")):
                    # Claude is starting a step. A paragraph break tells the voice server the
                    # sentence said so far is complete, so it is spoken now, not after the step
                    # (2026-12-18: "I'll run the save helper now" was heard 18 s late).
                    spoken.append("\n\n")
                    yield "\n\n"
                d = inner.get("delta", {})
                if d.get("type") == "text_delta" and d.get("text"):
                    got_delta = True  # Claude is producing text (a note or the answer)
                    say = splitter.feed(d["text"])
                    if say and (spoken or say.strip()):  # skip blank gaps before the answer
                        spoken.append(say)
                        yield say
            elif t == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") != "tool_use":
                        continue
                    name, inp = block.get("name"), block.get("input") or {}
                    if name in ("Agent", "Task") and not sub:
                        helpers.add(block.get("id"))
                        notes_add("agent", f"Handing this to {EXPERT_MODEL.title()}: "
                                           f"{inp.get('description', 'a harder task')}")
                    else:
                        kind, line = describe_tool(name, inp)
                        notes_add(kind, f"{EXPERT_MODEL.title()} · {line}" if sub else line)
            elif t == "user":
                content = ev.get("message", {}).get("content", [])
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_result" and block.get("tool_use_id") in helpers:
                        helpers.discard(block["tool_use_id"])
                        notes_add("agent", f"{EXPERT_MODEL.title()} finished; preparing the answer")
                    elif block.get("type") == "tool_result" and block.get("is_error"):
                        res = block.get("content")
                        if isinstance(res, list):
                            res = " ".join(b.get("text", "") for b in res if isinstance(b, dict))
                        notes_add("error", res or "That step failed")
            elif t == "result":
                pending_results -= 1
                finished = True
                record_usage(ev, utterance=text)
                say = splitter.flush()
                if say and (spoken or say.strip()):
                    spoken.append(say)
                    yield say
                if not got_delta and ev.get("result"):
                    say = NOTE_RE.sub("", ev["result"]).strip()
                    if say:
                        spoken.append(say)
                        yield say
                return
    finally:
        _set_working(False)
        # Record whatever was actually produced (even if interrupted).
        heard = "".join(spoken)
        history.append((text, heard))
        if not finished:
            interrupt_note = ("(The learner interrupted you. They only heard the start of your last reply: "
                              f"\"{heard[:200]}\". Treat the rest as NOT said. Learner says: )")
        if time.time() - t0 > 0:
            log(f"turn done in {time.time()-t0:.1f}s, {len(''.join(spoken))} chars")
            refresh_apify()


WORKING_FILE = os.path.join(RUN_DIR, "working")
# What Claude is doing this turn (working notes + tool steps), one "kind<TAB>text" per line,
# shown by overlay.qml in a box above the status badge. Never spoken.
NOTES_FILE = os.path.join(RUN_DIR, "notes")
NOTE_RE = re.compile(r"<note>.*?(</note>|$)", re.S)


# Model, context and plan usage (5-hour / weekly limits), shown under the notes box.
STATUS_FILE = os.path.join(RUN_DIR, "status.json")
# stop.sh deletes the run folder, so a second copy outside it carries the last known figures
# across restarts (2026-12-20: after a restart the bar showed no usage until the first turn).
STATUS_KEEP = os.path.expanduser("~/.local/state/voice-tutor/status.json")
status = {}
for _p in (STATUS_FILE, STATUS_KEEP):
    try:
        status = json.load(open(_p))
        break
    except (OSError, ValueError):
        pass
status.pop("ctx", None)  # a new Claude session starts with an empty context
APIFY_TOKEN_FILE = os.path.expanduser("~/.config/apify/token")
_apify_at = 0


def refresh_apify(min_gap=600):
    """Month-to-date Apify spend and cap (used by the research command), for the bar.
    Called at start and after a turn, at most once per min_gap seconds; never blocks a turn."""
    global _apify_at
    if time.time() - _apify_at < min_gap or not os.path.exists(APIFY_TOKEN_FILE):
        return
    _apify_at = time.time()

    def go():
        try:
            import urllib.request
            req = urllib.request.Request("https://api.apify.com/v2/users/me/limits", headers={
                "Authorization": "Bearer " + open(APIFY_TOKEN_FILE).read().strip()})
            d = json.load(urllib.request.urlopen(req, timeout=15))["data"]
            status["apify_usd"] = round(d["current"]["monthlyUsageUsd"], 2)
            status["apify_cap"] = d["limits"]["maxMonthlyUsageUsd"]
            update_status({})
        except Exception as e:  # noqa: BLE001 - a missing figure must never hurt the tutor
            log(f"apify usage not read: {type(e).__name__}")
    threading.Thread(target=go, daemon=True).start()


def _pretty_model(m):
    """claude-sonnet-5-5 -> Sonnet 5.5"""
    mm = re.match(r"claude-([a-z]+)-(\d+)-(\d+)", m or "")
    return f"{mm.group(1).title()} {mm.group(2)}.{mm.group(3)}" if mm else (m or "")


def update_status(ev):
    """Pick model, context and plan-usage figures out of a stream event."""
    t, changed = ev.get("type"), False
    if t == "system" and ev.get("subtype") == "init" and ev.get("model"):
        status["model"] = _pretty_model(ev["model"])
        changed = True
    elif t == "rate_limit_event":
        win = (ev.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        for key, name in (("five_hour", "five"), ("seven_day", "week")):
            w = win.get(key)
            if w and w.get("utilization") is not None:
                status[name] = round(w["utilization"] * 100)
                status[name + "_reset"] = w.get("resetsAt")
                changed = True
    elif t == "assistant":
        u = ev.get("message", {}).get("usage") or {}
        ctx = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                           "cache_read_input_tokens"))
        if ctx:
            status["ctx"] = ctx
            changed = True
    elif t == "result":
        for mu in (ev.get("modelUsage") or {}).values():
            if mu.get("contextWindow"):
                status["ctx_size"] = mu["contextWindow"]
                changed = True
    if changed or not ev:
        try:
            for path in (STATUS_FILE, STATUS_KEEP):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path + ".tmp", "w") as f:
                    json.dump(status, f)
                os.replace(path + ".tmp", path)
        except OSError:
            pass


def notes_reset():
    try:
        open(NOTES_FILE, "w").close()
    except OSError:
        pass


def notes_add(kind, text):
    text = " ".join(str(text).split())
    if not text:
        return
    if len(text) > 160:
        text = text[:157] + "…"
    try:
        with open(NOTES_FILE, "a") as f:
            f.write(f"{kind}\t{text}\n")
    except OSError:
        pass


def _short(path):
    path = str(path or "")
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path


def describe_tool(name, inp):
    """One readable line for a tool call, like Claude Code shows in the terminal."""
    inp = inp or {}
    if name == "Read":
        return "read", f"Reading {_short(inp.get('file_path'))}"
    if name == "Grep":
        where = f" in {_short(inp['path'])}" if inp.get("path") else ""
        return "search", f"Searching for '{inp.get('pattern', '')}'{where}"
    if name == "Glob":
        return "search", f"Looking for files {inp.get('pattern', '')}"
    if name == "Bash":
        return "run", inp.get("description") or f"Running {inp.get('command', '')}"
    if name in ("Edit", "Write"):
        return "edit", f"{'Editing' if name == 'Edit' else 'Writing'} {_short(inp.get('file_path'))}"
    if name == "WebSearch":
        return "web", f"Web search: {inp.get('query', '')}"
    if name == "WebFetch":
        return "web", f"Opening {inp.get('url', '')}"
    return "run", name


class NoteSplitter:
    """Splits streamed text into spoken text and <note>...</note> notes, even when a
    tag is cut across deltas. Notes go to the notes file; the rest is returned."""
    OPEN, CLOSE = "<note>", "</note>"

    def __init__(self):
        self.buf, self.inside, self.note = "", False, ""

    def feed(self, s):
        self.buf += s
        out = []
        while True:
            tag = self.CLOSE if self.inside else self.OPEN
            i = self.buf.find(tag)
            if i >= 0:
                part, self.buf = self.buf[:i], self.buf[i + len(tag):]
            else:
                # Hold back a tail that could be the start of a tag.
                keep = next((k for k in range(min(len(tag) - 1, len(self.buf)), 0, -1)
                             if tag.startswith(self.buf[-k:])), 0)
                part, self.buf = self.buf[:len(self.buf) - keep], self.buf[len(self.buf) - keep:]
            if self.inside:
                self.note += part
            else:
                out.append(part)
            if i < 0:
                return "".join(out)
            if self.inside:
                notes_add("note", self.note)
                self.note = ""
            self.inside = not self.inside

    def flush(self):
        rest, self.buf = self.buf, ""
        if self.inside:
            notes_add("note", self.note + rest)
            self.note, self.inside = "", False
            return ""
        return rest


def _set_working(on):
    """While this file exists, Claude has the user's words and is working on a reply
    (possibly silently: searching, running tools, waiting for an approval)."""
    try:
        if on:
            with open(WORKING_FILE, "w") as f:
                f.write(str(time.time()))
        else:
            os.remove(WORKING_FILE)
    except OSError:
        pass


def approval_pending():
    return os.path.exists(APPROVAL_REQ)


def askpass_pending():
    """The overlay is asking for the sudo password (see ./askpass)."""
    return os.path.exists(os.path.join(RUN_DIR, "askpass.json"))


def current_approval():
    try:
        with open(APPROVAL_REQ) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


YES_RE = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|go( ahead)?|do it|allow( it)?|approved?|"
                    r"confirm(ed)?|proceed|please do)\b", re.I)
NO_RE = re.compile(r"^\W*(no|nope|nah|don'?t|do not|stop|cancel|deny|reject|wait|hold on)\b", re.I)


def answer_approval_by_voice(utterance):
    """Turn a spoken reply into an approval decision. Returns text to speak instead of
    resuming Claude when voice can't be used (dangerous action), else None."""
    req = current_approval()
    if not req:
        return None
    if YES_RE.search(utterance) and not NO_RE.search(utterance):
        if req.get("level") == "danger":
            return ("That one needs a key press to be safe. Press Super Alt Y to allow it, "
                    "or Super Alt N to cancel.")
        decision, note = "allow", ""
    elif NO_RE.search(utterance):
        decision, note = "deny", f"They said: \"{utterance}\""
    else:
        # Anything else (a question, a change of plan) declines and passes their words on.
        decision, note = "deny", (f"Instead of answering yes or no they said: \"{utterance}\". "
                                  "Respond to that.")
    tmp = APPROVAL_DEC + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"id": req["id"], "decision": decision, "via": "voice", "note": note}, f)
    os.replace(tmp, APPROVAL_DEC)
    log(f"voice approval: {decision} ({utterance!r})")
    return None


SWITCH_RE = re.compile(r"\b(switch|change|go back|move|swap|use|try)\b.*?\b(" + "|".join(MODELS) + r")\b", re.I)


def model_switch_request(utterance):
    """'switch to Opus' / 'go back to Sonnet' -> 'opus' / 'sonnet', else None. Short
    commands only, so a question that merely mentions a model goes to Claude."""
    m = SWITCH_RE.search(utterance)
    if m and len(utterance.split()) <= 10:
        return m.group(2).lower()
    return None


def switch_model(name):
    """Restart Claude on another model; the conversation so far is carried over."""
    global MODEL, suspended
    if suspended is not None:
        suspended.close()
        suspended = None
    MODEL = name
    status["model"] = MODELS[name]
    update_status({})  # writes the status file
    start()
    log(f"model switched to {name} by voice")


def last_user(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return c or ""
    return ""


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._json(200, {"object": "list", "data": [{"id": "claude-tutor", "object": "model"}]})
        else:
            self._json(200, {"ok": True})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        if not self.path.endswith("/chat/completions"):
            return self._json(404, {"error": "not found"})
        msgs = body.get("messages", [])
        text = last_user(msgs)
        cid, created = "chatcmpl-" + uuid.uuid4().hex[:12], int(time.time())

        def chunk(delta, finish=None):
            return "data: " + json.dumps({
                "id": cid, "object": "chat.completion.chunk", "created": created,
                "model": "claude-tutor",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }) + "\n\n"

        def reply_locally(content):
            """Answer without Claude (warm-up pings, held fragments)."""
            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                payload = (chunk({"role": "assistant", "content": content}) + chunk({}, "stop")
                           + "data: [DONE]\n\n").encode()
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                self._json(200, {"id": cid, "object": "chat.completion", "created": created,
                                 "model": "claude-tutor",
                                 "choices": [{"index": 0, "finish_reason": "stop",
                                              "message": {"role": "assistant", "content": content}}]})

        # The voice server's start-up warm-up ping: never send it to Claude.
        if text == "Hello" and any(m.get("content") == "You are a helpful assistant" for m in msgs):
            return reply_locally("Hi.")

        if PTT_FILE:
            utterance = collect_ptt_turn(text)
            if utterance is None:  # superseded by a later piece of the same turn
                try:
                    reply_locally("")
                except OSError:
                    pass
                return
        else:
            utterance = collect_turn(text)
            if utterance is None:
                return reply_locally("")  # still waiting for "over": stay silent
        # Spoken answer to a pending approval: record the decision, then carry on with
        # the reply Claude was in the middle of instead of starting a new turn.
        resume = False
        if approval_pending():
            say_instead = answer_approval_by_voice(utterance)
            if say_instead:
                return reply_locally(say_instead)
            resume = True

        wanted = None if resume else model_switch_request(utterance)
        if wanted:
            if wanted == MODEL:
                return reply_locally(f"I'm already on {MODELS[wanted]}.")
            got = lock.acquire(timeout=20)  # a stuck turn is restarted by the switch anyway
            try:
                switch_model(wanted)
            finally:
                if got:
                    lock.release()
            extra = "" if not has_helper(wanted) else f" I'll still hand hard tasks to {EXPERT_MODEL.title()}."
            return reply_locally(f"Okay, I've switched to {MODELS[wanted]}.{extra}")

        text = take_desktop_activity() + utterance

        if not lock.acquire(timeout=20):
            log("lock busy >20s; restarting claude")
            start()
            lock.acquire()
        global suspended
        try:
            if suspended is not None:
                if resume:
                    gen, suspended = suspended, None
                    log("resuming the reply that was waiting for approval")
                else:
                    suspended.close()  # a new turn: the old reply counts as interrupted
                    suspended = None
                    gen = ask(text)
            elif resume:
                return reply_locally("")  # the waiting reply already finished elsewhere
            else:
                gen = ask(text)

            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()

                def w(s):
                    d = s.encode()
                    self.wfile.write(f"{len(d):x}\r\n".encode() + d + b"\r\n")
                    self.wfile.flush()
                try:
                    w(chunk({"role": "assistant", "content": ""}))
                    for piece in gen:
                        if piece is None:
                            w(": waiting\n\n")  # SSE comment: keeps the line alive, detects hang-ups
                        else:
                            w(chunk({"content": piece}))
                    w(chunk({}, "stop"))
                    w("data: [DONE]\n\n")
                    self.wfile.write(b"0\r\n\r\n")
                except (BrokenPipeError, ConnectionResetError, OSError):
                    # Hung up (learner tapped to talk). Keep the reply paused: if they were
                    # answering an approval it resumes; otherwise the next turn closes it.
                    suspended = gen
            else:
                out = "".join(p for p in gen if p)
                self._json(200, {
                    "id": cid, "object": "chat.completion", "created": created,
                    "model": "claude-tutor",
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": out}}],
                })
        finally:
            lock.release()


if __name__ == "__main__":
    status.setdefault("model", MODELS.get(MODEL, MODEL))
    update_status({})   # show what is known straight away, before the first turn
    refresh_apify(0)
    threading.Thread(target=_watch_desktop, daemon=True).start()
    log(f"over-mode {'ON' if OVER_MODE else 'OFF'}")
    start()
    log(f"listening on http://127.0.0.1:{PORT}/v1")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
