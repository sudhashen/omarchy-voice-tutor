#!/usr/bin/env python3
"""Ask Claude to review a day's activity summary and suggest more efficient ways of working.

Usage: review.py [YYYY-MM-DD]     (default: today)
Writes ~/.local/share/activity-recorder/reviews/<day>.md (+ latest.md) and shows a
notification. Uses your Claude Code login (Max plan); only the compact summary is sent.
"""
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from summarize import DATA_DIR, summarize  # noqa: E402

REVIEW_DIR = os.path.join(DATA_DIR, "reviews")
MODEL = os.environ.get("REVIEW_MODEL", "sonnet")

INSTRUCTIONS = """You review how someone used their Omarchy (Arch Linux + Hyprland) computer today and coach them to work more efficiently. They are learning Linux and AI on this machine and want honest, specific feedback.

You get a usage summary (shortcuts used, navigation keys, mouse vs keyboard, typing counts, editor keys, shell commands) and their real key bindings.

Write a short review in Markdown:
1. "Today at a glance": 2-3 sentences on how the day went.
2. "Top 3 improvements": each a specific habit seen in the data, why it is slow, and the exact faster alternative (a real binding from their list, a Vim motion, a shell trick). Quote the numbers from the data.
3. "Doing well": 1-2 things they did efficiently.
4. "Try tomorrow": one small, concrete practice goal.
Only recommend bindings that appear in their binding list. Do not invent data; if the data is thin, say so and keep it brief. Under 350 words."""


def bindings():
    try:
        out = subprocess.run(["omarchy", "menu", "keybindings", "--print"],
                             capture_output=True, text=True, timeout=20).stdout
        return out.strip()[:8000]
    except (OSError, subprocess.SubprocessError):
        return "(bindings unavailable)"


def notify(msg):
    if shutil.which("omarchy-notification-send"):
        subprocess.run(["omarchy-notification-send", msg], check=False)


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y-%m-%d")
    summary = summarize(day)
    if summary.startswith("No activity"):
        print(summary)
        return
    prompt = f"{summary}\n\n# Their key bindings\n{bindings()}"
    claude = shutil.which("claude") or os.path.expanduser("~/.local/share/mise/command-wrappers/bin/claude")
    res = subprocess.run(
        [claude, "-p", prompt, "--model", MODEL, "--tools", "", "--output-format", "json",
         "--system-prompt", INSTRUCTIONS, "--no-session-persistence"],
        capture_output=True, text=True, timeout=300, cwd=os.path.expanduser("~"))
    try:
        out = json.loads(res.stdout)
    except ValueError:
        sys.exit(f"review failed: {res.stderr[:500] or res.stdout[:500]}")
    text = out.get("result", "").strip()
    os.makedirs(REVIEW_DIR, exist_ok=True)
    path = os.path.join(REVIEW_DIR, f"{day}.md")
    with open(path, "w") as f:
        f.write(text + "\n")
    shutil.copyfile(path, os.path.join(REVIEW_DIR, "latest.md"))
    u = out.get("usage", {})
    with open(os.path.join(REVIEW_DIR, "usage.jsonl"), "a") as f:
        f.write(json.dumps({"day": day, "model": MODEL, "output": u.get("output_tokens"),
                            "input": (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                                      + u.get("cache_creation_input_tokens", 0)),
                            "cost_usd": out.get("total_cost_usd")}) + "\n")
    print(text)
    print(f"\n(saved to {path})")
    notify(f"Your activity review for {day} is ready. Ask the voice tutor \"how did I do today?\"")


if __name__ == "__main__":
    main()
