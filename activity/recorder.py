#!/usr/bin/env python3
"""Activity recorder: how you use this computer, for later efficiency feedback.

Records (to ~/.local/share/activity-recorder/YYYY-MM-DD.jsonl):
  - Hyprland activity: app focus, windows opened/closed, workspace switches, menus
  - Shortcuts: any key pressed with Super / Ctrl / Alt   (e.g. "SUPER+W")
  - Navigation keys: arrows, Home/End, PgUp/PgDn, Tab, Backspace, Delete, Esc, Enter
  - Typing: per-app character COUNTS only - never the letters
  - Editors (Vim/Neovim/Helix): individual keys, since single letters are commands there
  - Mouse: clicks (button + app, so mouse vs shortcut use can be told apart)
Never records anything while a password prompt, password manager or lock screen
is focused. Raw logs older than RETENTION_DAYS are deleted.

Key capture needs read access to /dev/input (user in the `input` group); without it
only the Hyprland activity is recorded.
"""
import glob
import json
import os
import re
import select
import socket
import struct
import sys
import threading
import time

DATA_DIR = os.path.expanduser(os.environ.get("ACTIVITY_DIR", "~/.local/share/activity-recorder"))
RETENTION_DAYS = int(os.environ.get("ACTIVITY_RETENTION_DAYS", "14"))
EVENT = struct.Struct("qqHHi")  # struct input_event on 64-bit Linux
EV_KEY, KEY_A, BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 1, 30, 272, 273, 274

# Focused apps/titles where NOTHING is recorded (not even counts).
PRIVATE = re.compile(r"(?i)(1password|bitwarden|keepass|pinentry|polkit|gcr-prompter|hyprlock|"
                     r"seahorse|password|passphrase|authenticat|sign.?in|log.?in)")
# Windows where single keys are commands, so individual keys are worth recording.
EDITOR = re.compile(r"(?i)(^|[\s/:-])(n?vim?|nvim|hx|helix)(\s|$|:)|neovide")

NAMES = {1: "ESC", 14: "BACKSPACE", 15: "TAB", 28: "ENTER", 57: "SPACE", 111: "DELETE",
         102: "HOME", 107: "END", 104: "PAGEUP", 109: "PAGEDOWN", 103: "UP", 108: "DOWN",
         105: "LEFT", 106: "RIGHT", 110: "INSERT", 99: "PRINT", 119: "PAUSE", 58: "CAPSLOCK",
         12: "MINUS", 13: "EQUAL", 26: "LEFTBRACE", 27: "RIGHTBRACE", 39: "SEMICOLON", 40: "APOSTROPHE",
         41: "GRAVE", 43: "BACKSLASH", 51: "COMMA", 52: "DOT", 53: "SLASH"}
NAMES.update({c: k for c, k in zip(range(2, 12), "1234567890")})
NAMES.update({c: k for c, k in zip(range(16, 26), "QWERTYUIOP")})
NAMES.update({c: k for c, k in zip(range(30, 39), "ASDFGHJKL")})
NAMES.update({c: k for c, k in zip(range(44, 51), "ZXCVBNM")})
NAMES.update({59 + i: f"F{i + 1}" for i in range(10)})
NAMES.update({87: "F11", 88: "F12"})
MODS = {29: "CTRL", 97: "CTRL", 42: "SHIFT", 54: "SHIFT", 56: "ALT", 100: "ALT", 125: "SUPER", 126: "SUPER"}
NAV = {"ESC", "BACKSPACE", "TAB", "ENTER", "DELETE", "HOME", "END", "PAGEUP", "PAGEDOWN",
       "UP", "DOWN", "LEFT", "RIGHT"}
EDITOR_CHARS = {"MINUS": "-", "EQUAL": "=", "LEFTBRACE": "[", "RIGHTBRACE": "]", "SEMICOLON": ";",
                "APOSTROPHE": "'", "GRAVE": "`", "BACKSLASH": "\\", "COMMA": ",", "DOT": ".", "SLASH": "/",
                "SPACE": " "}

lock = threading.Lock()
focus = {"app": "", "title": ""}
counts = {}  # (kind, app) -> n, flushed every minute


def write(rec):
    rec = {"t": round(time.time(), 2), **rec}
    with lock:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, time.strftime("%Y-%m-%d") + ".jsonl"), "a") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def private():
    return bool(PRIVATE.search(focus["app"]) or PRIVATE.search(focus["title"]))


def bump(kind, n=1):
    key = (kind, focus["app"] or "?")
    with lock:
        counts[key] = counts.get(key, 0) + n


def flusher():
    while True:
        time.sleep(60)
        with lock:
            items = list(counts.items())
            counts.clear()
        for (kind, app), n in items:
            write({"k": kind, "app": app, "n": n})
        prune()


def prune():
    cutoff = time.time() - RETENTION_DAYS * 86400
    for f in glob.glob(os.path.join(DATA_DIR, "*.jsonl")):
        if os.path.getmtime(f) < cutoff:
            os.remove(f)


# --- Hyprland activity ----------------------------------------------------------------
def hypr_socket():
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    base = os.path.join(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), "hypr")
    if sig and os.path.exists(os.path.join(base, sig, ".socket2.sock")):
        return os.path.join(base, sig, ".socket2.sock")
    socks = sorted(glob.glob(os.path.join(base, "*", ".socket2.sock")), key=os.path.getmtime)
    return socks[-1] if socks else None


def watch_hyprland():
    while True:
        path = hypr_socket()
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            buf = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    name, _, data = line.decode(errors="replace").partition(">>")
                    handle_hypr(name, data)
        except (OSError, TypeError):
            pass
        time.sleep(5)


def handle_hypr(name, data):
    p = data.split(",")
    if name == "activewindow":
        app, title = p[0], ",".join(p[1:])
        changed = app != focus["app"]
        focus["app"], focus["title"] = app, title
        if changed and not private():
            write({"k": "focus", "app": app, "editor": bool(EDITOR.search(title))})
    elif name == "windowtitlev2" and len(p) >= 2:
        focus["title"] = ",".join(p[1:])  # keep editor/private detection current; title not stored
    elif name == "workspacev2" and len(p) >= 2:
        write({"k": "workspace", "ws": p[1]})
    elif name == "openwindow" and len(p) >= 3:
        write({"k": "open", "app": p[2]})
    elif name == "closewindow":
        write({"k": "close"})
    elif name in ("openlayer", "closelayer"):
        write({"k": name, "layer": data})
    elif name == "fullscreen":
        write({"k": "fullscreen", "on": data == "1"})
    elif name == "changefloatingmode" and len(p) >= 2:
        write({"k": "floating", "on": p[1] == "1"})


# --- keyboard and mouse (evdev) ----------------------------------------------------------
def has_bit(cap_hex, bit):
    words = cap_hex.split()[::-1]  # lowest word last in sysfs
    word, off = divmod(bit, 64)
    return word < len(words) and bool(int(words[word], 16) >> off & 1)


def input_devices():
    keyboards, pointers = [], []
    for ev in glob.glob("/sys/class/input/event*"):
        try:
            caps = open(os.path.join(ev, "device/capabilities/key")).read()
        except OSError:
            continue
        dev = "/dev/input/" + os.path.basename(ev)
        if has_bit(caps, KEY_A):
            keyboards.append(dev)
        elif has_bit(caps, BTN_LEFT):
            pointers.append(dev)
    return keyboards, pointers


def watch_input():
    held = set()
    last_note = None  # only log device changes, not every 30s rescan
    while True:
        keyboards, pointers = input_devices()
        fds = {}
        for dev in keyboards + pointers:
            try:
                fds[os.open(dev, os.O_RDONLY | os.O_NONBLOCK)] = dev in keyboards
            except PermissionError:
                pass
            except OSError:
                pass
        if not fds:
            write({"k": "note", "msg": "no access to keyboard/mouse devices (add user to 'input' group)"})
            time.sleep(300)
            continue
        note = (f"capturing {sum(fds.values())} keyboard(s), "
                f"{len(fds) - sum(fds.values())} pointer(s)")
        if note != last_note:
            write({"k": "note", "msg": note})
            last_note = note
        rescan_at = time.time() + 30
        try:
            while time.time() < rescan_at:
                ready, _, _ = select.select(list(fds), [], [], 5)
                for fd in ready:
                    try:
                        data = os.read(fd, EVENT.size * 64)
                    except BlockingIOError:
                        continue
                    for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                        _, _, etype, code, value = EVENT.unpack_from(data, i)
                        if etype == EV_KEY:
                            on_key(code, value, held, is_keyboard=fds[fd])
        except OSError:
            pass  # device unplugged: rescan
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass


def on_key(code, value, held, is_keyboard):
    if code in (BTN_LEFT, BTN_RIGHT, BTN_MIDDLE):
        if value == 1 and not private():
            write({"k": "click", "btn": {BTN_LEFT: "L", BTN_RIGHT: "R", BTN_MIDDLE: "M"}[code],
                   "app": focus["app"]})
        return
    if not is_keyboard:
        return
    if code in MODS:
        (held.add if value else held.discard)(MODS[code])
        return
    if value != 1:  # 1 = press, 2 = auto-repeat, 0 = release
        if value == 2 and not private() and NAMES.get(code) in NAV:
            bump("repeat:" + NAMES[code])
        return
    if private():
        return
    name = NAMES.get(code, f"KEY{code}")
    chord_mods = [m for m in ("SUPER", "CTRL", "ALT") if m in held]
    in_editor = bool(EDITOR.search(focus["title"]))
    if chord_mods:
        mods = chord_mods + (["SHIFT"] if "SHIFT" in held else [])
        write({"k": "chord", "keys": "+".join(mods + [name]), "app": focus["app"]})
    elif in_editor:
        ch = name.lower() if len(name) == 1 else EDITOR_CHARS.get(name, name)
        if "SHIFT" in held and len(ch) == 1 and ch.isalpha():
            ch = ch.upper()
        write({"k": "edkey", "key": ch, "app": focus["app"]})
    elif name in NAV:
        write({"k": "nav", "key": name, "app": focus["app"]})
    else:
        bump("typed")  # ordinary typing: count only, never the character


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.chmod(DATA_DIR, 0o700)
    write({"k": "note", "msg": "recorder started"})
    for target in (watch_hyprland, watch_input, flusher):
        threading.Thread(target=target, daemon=True).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        write({"k": "note", "msg": "recorder stopped"})


if __name__ == "__main__":
    main()
