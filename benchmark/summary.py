#!/usr/bin/env python3
"""Print a Markdown summary of a results file."""
import json
import os
import sys
from statistics import mean

HERE = os.path.dirname(os.path.abspath(__file__))
rows = json.load(open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results.json")))
arms = list(dict.fromkeys(r["arm"] for r in rows))
tasks = list(dict.fromkeys(r["task"] for r in rows if r["level"]))
reps = {a: len({r["rep"] for r in rows if r["arm"] == a}) for a in arms}


def per_rep(arm, value):
    return [sum(value(r) for r in rows if r["arm"] == arm and r["rep"] == i) for i in range(reps[arm])]


base = mean(per_rep("opus", lambda r: r["usd"])) if "opus" in arms else None
print("| setup | passed | USD for 7 tasks (min-max) | vs opus | output tok | all tokens | seconds |")
print("|---|---|---|---|---|---|---|")
for a in arms:
    mine = [r for r in rows if r["arm"] == a and r["level"]]
    usd = per_rep(a, lambda r: r["usd"])
    print(f"| {a} | {sum(r['pass'] for r in mine)}/{len(mine)} | ${mean(usd):.3f} ({min(usd):.3f}-{max(usd):.3f}) | "
          f"{f'{(mean(usd) / base - 1) * 100:+.0f}%' if base else ''} | {mean(per_rep(a, lambda r: r['tokens']['output'])):.0f} | "
          f"{mean(per_rep(a, lambda r: sum(r['tokens'].values()))) / 1000:.0f}K | {mean(per_rep(a, lambda r: r['seconds'])):.0f} |")
print("\n| task | " + " | ".join(arms) + " |\n|---|" + "---|" * len(arms))
for t in tasks:
    cells = []
    for a in arms:
        m = [r for r in rows if r["arm"] == a and r["task"] == t]
        cells.append(f"${mean(r['usd'] for r in m):.3f} {sum(r['pass'] for r in m)}/{len(m)}")
    print(f"| {t} (L{next(r['level'] for r in rows if r['task'] == t)}) | " + " | ".join(cells) + " |")
