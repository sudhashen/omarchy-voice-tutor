#!/usr/bin/env python3
"""Approval channel for the voice assistant: a tiny MCP server (stdio, no deps).

Claude Code (headless) calls the `approve` tool whenever an action needs permission
(--permission-prompt-tool mcp__voice__approve). We publish the request to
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

# Actions that must be confirmed by key/click, never by voice alone.
DANGER = re.compile(
    r"\b(rm|rmdir|shred|dd|mkfs\w*|fdisk|parted|wipefs|sudo|pkexec|su|doas|chmod\s+-R|chown|"
    r"kill|pkill|killall|reboot|shutdown|poweroff|systemctl|pacman|yay|paru|omarchy\s+(pkg|refresh|reinstall|update)|"
    r"git\s+(push|reset|clean|rebase|checkout\s+--|branch\s+-D)|curl|wget|ssh|scp|rsync|mv)\b"
    r"|>\s*[/~]|\|\s*(sh|bash|zsh)\b"
)
SENSITIVE_PATH = re.compile(r"(^/(etc|usr|boot|var|opt)/)|(/\.ssh/)|(/\.gnupg/)|(\.env$)")


def log(*a):
    print("[approval]", *a, file=sys.stderr, flush=True)


def describe(tool, inp):
    """Short human summary + risk level for a requested action."""
    if tool == "Bash":
        cmd = inp.get("command", "")
        level = "danger" if DANGER.search(cmd) else "normal"
        return f"Run command: {cmd}", inp.get("description", ""), level
    if tool in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        path = inp.get("file_path") or inp.get("notebook_path") or "?"
        level = "danger" if SENSITIVE_PATH.search(path) else "normal"
        verb = "Create/overwrite file" if tool == "Write" else "Edit file"
        return f"{verb}: {path}", "", level
    if tool == "WebFetch":
        return f"Fetch web page: {inp.get('url', '?')}", inp.get("prompt", "")[:120], "normal"
    return f"Use {tool}", json.dumps(inp)[:160], "danger"


def ask_user(tool, inp):
    summary, detail, level = describe(tool, inp)
    rid = uuid.uuid4().hex[:8]
    os.makedirs(RUN_DIR, exist_ok=True)
    try:
        os.remove(DEC)
    except OSError:
        pass
    req = {"id": rid, "tool": tool, "summary": summary, "detail": detail, "level": level,
           "since": int(time.time())}
    tmp = REQ + ".tmp"
    with open(tmp, "w") as f:
        json.dump(req, f)
    os.replace(tmp, REQ)
    log(f"asking [{level}]: {summary}")
    if PLAYER and os.path.exists(os.path.join(HERE, "beep.wav")):
        subprocess.Popen([PLAYER, os.path.join(HERE, "beep.wav")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    decision, note = "deny", "No answer from the user in time."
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
                    decision, note = d.get("decision", "deny"), d.get("note", "")
                    break
        except (OSError, ValueError):
            pass
        time.sleep(0.1)

    for f in (REQ, DEC):
        try:
            os.remove(f)
        except OSError:
            pass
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
