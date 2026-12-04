#!/usr/bin/env python3
"""Condense a day of activity logs into a compact text report for review.

Usage: summarize.py [YYYY-MM-DD]   (default: today)
The report is what Claude sees - never the raw log - so it stays small (~1-2k tokens).
"""
import bisect
import collections
import json
import os
import re
import sys
import time

DATA_DIR = os.path.expanduser(os.environ.get("ACTIVITY_DIR", "~/.local/share/activity-recorder"))
HIST = os.path.expanduser("~/.bash_history")
SECRET = re.compile(r"(?i)(pass(word)?|token|secret|api[_-]?key|auth|bearer|credential)\S*\s*[=:]?\s*\S+")


def load(day):
    path = os.path.join(DATA_DIR, f"{day}.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    for line in open(path):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def runs(events, kind_key, min_len, gap=1.5):
    """Runs of the same key pressed repeatedly (e.g. DOWN x 25 in a row)."""
    found, cur = [], None
    for e in events:
        k = (e.get("app"), e.get(kind_key))
        if cur and k == cur["k"] and e["t"] - cur["last"] <= gap:
            cur["n"] += 1
            cur["last"] = e["t"]
        else:
            if cur and cur["n"] >= min_len:
                found.append(cur)
            cur = {"k": k, "n": 1, "last": e["t"]}
    if cur and cur["n"] >= min_len:
        found.append(cur)
    return found


def shell_commands(day):
    """Commands from bash history with timestamps (#epoch lines) on that day, redacted."""
    if not os.path.exists(HIST):
        return []
    cmds, ts = [], None
    for line in open(HIST, errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("#") and line[1:].isdigit():
            ts = int(line[1:])
            continue
        if ts and time.strftime("%Y-%m-%d", time.localtime(ts)) == day and line.strip():
            cmds.append(SECRET.sub(r"\1=<redacted>", line)[:160])
        ts = None
    return cmds


def summarize(day):
    ev = load(day)
    if not ev:
        return f"No activity recorded for {day}."
    L = [f"# Activity summary for {day}"]
    notes = [e["msg"] for e in ev if e["k"] == "note"]
    if notes:
        L.append("Recorder notes: " + "; ".join(dict.fromkeys(notes)))

    # Active minutes per app: a minute counts if any event happened while that app had focus.
    app, minutes = "", collections.defaultdict(set)
    for e in ev:
        if e["k"] == "focus":
            app = e.get("app", "")
        if app:
            minutes[app].add(int(e["t"] // 60))
    if minutes:
        L.append("\n## Active minutes per app")
        for a, m in sorted(minutes.items(), key=lambda x: -len(x[1]))[:10]:
            L.append(f"- {a}: {len(m)}")

    chords = [e for e in ev if e["k"] == "chord"]
    if chords:
        c = collections.Counter(e["keys"] for e in chords)
        L.append(f"\n## Shortcuts used ({len(chords)} total, {len(c)} distinct)")
        L.append(", ".join(f"{k} x{n}" for k, n in c.most_common(30)))

    # How window focus and workspaces changed: keyboard vs mouse vs other.
    focus_ev = [e for e in ev if e["k"] == "focus"]
    ws_ev = [e for e in ev if e["k"] == "workspace"]

    inputs = [(e["t"], e["k"]) for e in ev if e["k"] in ("chord", "click")]
    times = [t for t, _ in inputs]

    def cause(t):
        """What triggered a change: an input event in the 1.2s before it."""
        lo, hi = bisect.bisect_left(times, t - 1.2), bisect.bisect_left(times, t)
        kinds = {k for _, k in inputs[lo:hi]}
        if "chord" in kinds:
            return "keyboard"
        if "click" in kinds:
            return "mouse"
        return "other (gesture, new window, menu)"
    if focus_ev:
        L.append(f"\n## App focus changes: {len(focus_ev)}")
        L.append(", ".join(f"{k} {n}" for k, n in collections.Counter(cause(e["t"]) for e in focus_ev).items()))
    if ws_ev:
        L.append(f"## Workspace switches: {len(ws_ev)}")
        L.append(", ".join(f"{k} {n}" for k, n in collections.Counter(cause(e["t"]) for e in ws_ev).items()))

    clicks = collections.Counter(e.get("app") for e in ev if e["k"] == "click")
    if clicks:
        L.append("\n## Mouse clicks per app")
        L.append(", ".join(f"{a} {n}" for a, n in clicks.most_common(8)))

    nav = [e for e in ev if e["k"] == "nav"]
    if nav:
        L.append("\n## Navigation keys per app")
        per = collections.defaultdict(collections.Counter)
        for e in nav:
            per[e.get("app")][e["key"]] += 1
        for a, c in sorted(per.items(), key=lambda x: -sum(x[1].values()))[:8]:
            L.append(f"- {a}: " + ", ".join(f"{k} {n}" for k, n in c.most_common(8)))
        long_runs = sorted(runs(nav, "key", 8), key=lambda r: -r["n"])[:10]
        if long_runs:
            L.append("Long runs of one key pressed repeatedly: " +
                     "; ".join(f"{r['k'][1]} x{r['n']} in {r['k'][0]}" for r in long_runs))

    rep = collections.Counter()
    typed = collections.Counter()
    for e in ev:
        if e["k"].startswith("repeat:"):
            rep[(e["app"], e["k"][7:])] += e["n"]
        elif e["k"] == "typed":
            typed[e["app"]] += e["n"]
    if rep:
        L.append("Keys held down to auto-repeat (repeat events): " +
                 ", ".join(f"{k} in {a} {n}" for (a, k), n in rep.most_common(6)))
    if typed:
        L.append("\n## Typing (character counts only)")
        bs = collections.Counter(e.get("app") for e in nav if e["key"] == "BACKSPACE")
        L.append(", ".join(f"{a} {n} chars ({bs.get(a, 0)} backspaces)" for a, n in typed.most_common(8)))

    ed = [e for e in ev if e["k"] == "edkey"]
    if ed:
        c = collections.Counter(e["key"] for e in ed)
        L.append(f"\n## Editor (Vim/Helix) keys: {len(ed)}")
        L.append("Most used: " + ", ".join(f"'{k}' {n}" for k, n in c.most_common(25)))
        er = sorted(runs(ed, "key", 6), key=lambda r: -r["n"])[:8]
        if er:
            L.append("Long repeats: " + "; ".join(f"'{r['k'][1]}' x{r['n']}" for r in er))

    layers = collections.Counter(e.get("layer") for e in ev if e["k"] == "openlayer")
    if layers:
        L.append("\n## Menus/overlays opened: " + ", ".join(f"{a} {n}" for a, n in layers.most_common(8)))

    cmds = shell_commands(day)
    if cmds:
        first = collections.Counter(c.split()[0] for c in cmds if c.split())
        L.append(f"\n## Shell commands ({len(cmds)})")
        L.append("By program: " + ", ".join(f"{k} {n}" for k, n in first.most_common(15)))
        repeated = [c for c, n in collections.Counter(cmds).most_common(8) if n > 2 and len(c) > 15]
        if repeated:
            L.append("Long commands typed repeatedly: " + " | ".join(repeated))
        L.append("Last 25 commands: " + " | ".join(cmds[-25:]))
    return "\n".join(L)


if __name__ == "__main__":
    print(summarize(sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y-%m-%d")))
