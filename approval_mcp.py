#!/usr/bin/env python3
"""Approval channel for the voice assistant: a tiny MCP server (stdio, no deps).

Claude Code (headless) calls the `approve` tool for every action that is not a plain
look-up (--permission-prompt-tool mcp__voice__approve). policy.py sorts it:
  free  runs at once: files it changes are backed up, a card says what and why, it is logged
  ask   Allow / Deny on the overlay, by key, click or a spoken yes/no
  key   Allow / Deny by key or click only (sudo, disk tools, recursive delete)
For ask and key we publish the request to
$XDG_RUNTIME_DIR/voice-tutor/approval.json, which the overlay shows with Allow/Deny
buttons, then wait for a decision written by:
  - the overlay buttons or Super+Alt+Y / Super+Alt+N   (./approve yes|no)
  - the learner saying "yes"/"no" (the bridge writes it; not allowed for "danger")
No decision within APPROVAL_TIMEOUT seconds = deny.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

RUN_DIR = os.environ.get("VOICE_RUN_DIR") or os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "voice-tutor")
REQ = os.path.join(RUN_DIR, "approval.json")
DEC = os.path.join(RUN_DIR, "approval.decision")
TIMEOUT = float(os.environ.get("APPROVAL_TIMEOUT", "180"))
HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = shutil.which("pw-play") or shutil.which("paplay")

import policy  # the rules: which actions run freely, which ask, which need a key press

STATE_DIR = os.path.expanduser("~/.local/state/voice-tutor")
BACKUP_DIR = os.path.join(STATE_DIR, "backups")          # undo copies of files changed without asking
ACTIONS = os.environ.get("VOICE_ACTIONS_FILE") or os.path.join(HERE, "logs", "actions.jsonl")
NOTICE = os.path.join(RUN_DIR, "notice.json")            # the "doing this now" card for free actions
ASK_ALL = os.environ.get("VOICE_POLICY") == "ask-all"    # old behaviour: every action asks
KEEP_BACKUP_DAYS = 30


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "[approval]", *a, file=sys.stderr, flush=True)


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(path + ".tmp", path)


def backup(paths):
    """Copy files that are about to change, so a change made without asking can be undone."""
    made = []
    day = os.path.join(BACKUP_DIR, time.strftime("%Y%m%d"))
    for p in paths:
        try:
            os.makedirs(day, exist_ok=True)
            dest = os.path.join(day, time.strftime("%H%M%S") + "-" + p.strip("/").replace("/", "__"))
            shutil.copy2(p, dest)
            made.append(dest)
        except OSError as e:
            log(f"backup of {p} failed: {e}")
    return made


def prune_backups():
    try:
        for d in os.listdir(BACKUP_DIR):
            full = os.path.join(BACKUP_DIR, d)
            if os.path.isdir(full) and time.time() - os.path.getmtime(full) > KEEP_BACKUP_DAYS * 86400:
                shutil.rmtree(full, ignore_errors=True)
    except OSError:
        pass


def record(c, tool, decision, via, backups):
    """One line per action in logs/actions.jsonl (read it with ./actions)."""
    try:
        os.makedirs(os.path.dirname(ACTIONS), exist_ok=True)
        with open(ACTIONS, "a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "tier": c["tier"], "tool": tool,
                                "title": c["title"], "command": c["command"], "why_asked": c["why"],
                                "decision": decision, "via": via, "backups": backups}) + "\n")
    except OSError as e:
        log(f"action log failed: {e}")


def ask_user(tool, inp):
    c = policy.classify(tool, inp)
    if ASK_ALL and c["tier"] == "free":
        c.update(tier="ask", why="every action is set to ask (VOICE_POLICY=ask-all)")
    rid = uuid.uuid4().hex[:8]
    os.makedirs(RUN_DIR, exist_ok=True)

    if c["tier"] == "free":   # reversible and stays on this machine: back up, show, log, go
        made = backup(c["backups"])
        _write_json(NOTICE, {"id": rid, "title": c["title"], "command": c["command"],
                             "backups": len(made), "since": int(time.time())})
        record(c, tool, "ran without asking", "policy", made)
        log(f"free: {c['title']} | {c['command'][:160]}")
        return {"behavior": "allow", "updatedInput": inp}

    level = "danger" if c["tier"] == "key" else "normal"
    try:
        os.remove(DEC)
    except OSError:
        pass
    # title = plain-language reason (headline), command = small print, why = why it is asking.
    # summary/detail keep their old meaning for anything else that reads this file.
    _write_json(REQ, {"id": rid, "tool": tool, "title": c["title"], "command": c["command"], "why": c["why"],
                      "summary": (f"Run command: {c['command']}" if tool == "Bash" else c["title"]),
                      "detail": c["title"] if tool == "Bash" else "", "level": level, "since": int(time.time())})
    log(f"asking [{c['tier']}: {c['why']}]: {c['title']} | {c['command'][:160]}")
    beep = os.path.join(HERE, "sounds-local", "beep.wav")   # the user's own sound, if any
    if not os.path.exists(beep):
        beep = os.path.join(HERE, "beep.wav")
    if PLAYER and os.path.exists(beep):
        subprocess.Popen([PLAYER, beep],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    decision, note, via = "deny", "No answer from the user in time.", "timeout"
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        try:
            with open(DEC) as f:
                d = json.load(f)
            if d.get("id") in (rid, None):
                if d.get("via") == "voice" and level == "danger" and d.get("decision") == "allow":
                    pass  # ignore: allowing a dangerous action needs a key press or click
                    # (denying by voice is always fine - it is the safe direction)
                else:
                    decision, note, via = d.get("decision", "deny"), d.get("note", ""), d.get("via", "key")
                    break
        except (OSError, ValueError):
            pass
        time.sleep(0.1)

    for f in (REQ, DEC):
        try:
            os.remove(f)
        except OSError:
            pass
    made = backup(c["backups"]) if decision == "allow" else []
    record(c, tool, "allowed" if decision == "allow" else ("no answer" if via == "timeout" else "denied"), via, made)
    log(f"decision: {decision} {note!r}")
    if decision == "allow":
        return {"behavior": "allow", "updatedInput": inp}
    msg = "The user declined this action."
    if note:
        msg += f" {note}"
    return {"behavior": "deny", "message": msg}


TOOL = {
    "name": "approve",
    "description": "Ask the user (by voice/overlay) to approve a tool action.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "tool_name": {"type": "string"},
            "input": {"type": "object"},
            "tool_use_id": {"type": "string"},
        },
        "required": ["tool_name", "input"],
    },
}


def main():
    prune_backups()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue  # notification
        if method == "initialize":
            result = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "voice", "version": "1.0"}}
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "tools/call":
            args = msg.get("params", {}).get("arguments", {})
            out = ask_user(args.get("tool_name", "?"), args.get("input", {}) or {})
            result = {"content": [{"type": "text", "text": json.dumps(out)}]}
        elif method == "ping":
            result = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                         "error": {"code": -32601, "message": "method not found"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
