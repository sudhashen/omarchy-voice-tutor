#!/usr/bin/env python3
"""Summarise tutor token usage per lesson session from usage.jsonl.

Usage: python3 usage.py          (all sessions)
       python3 usage.py last     (most recent session only)
"""
import json
import os
import sys
from collections import OrderedDict

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usage.jsonl")
if not os.path.exists(path):
    sys.exit("No usage recorded yet.")

sessions = OrderedDict()
for line in open(path):
    r = json.loads(line)
    s = sessions.setdefault(r["session"], {"model": r["model"], "turns": 0, "input": 0, "output": 0,
                                            "cache_write": 0, "cache_read": 0, "cost_usd": 0.0,
                                            "start": r["ts"], "end": r["ts"]})
    s["turns"] += 1
    s["end"] = r["ts"]
    for k in ("input", "output", "cache_write", "cache_read", "cost_usd"):
        s[k] += r[k]

items = list(sessions.items())
if sys.argv[1:] == ["last"]:
    items = items[-1:]

print(f"{'session':16} {'model':7} {'turns':>5} {'output':>8} {'cache write':>11} {'cache read':>11} {'~API $':>8}")
for sid, s in items:
    print(f"{sid:16} {s['model']:7} {s['turns']:>5} {s['output']:>8,} {s['cache_write']:>11,} "
          f"{s['cache_read']:>11,} {s['cost_usd']:>8.3f}")
if len(items) > 1:
    tot = {k: sum(s[k] for _, s in items) for k in ("turns", "output", "cache_write", "cache_read", "cost_usd")}
    print(f"{'TOTAL':16} {'':7} {tot['turns']:>5} {tot['output']:>8,} {tot['cache_write']:>11,} "
          f"{tot['cache_read']:>11,} {tot['cost_usd']:>8.3f}")
print("\n~API $ is the list-price equivalent, a yardstick only: Max plan usage counts against your 5h/week limits.")
