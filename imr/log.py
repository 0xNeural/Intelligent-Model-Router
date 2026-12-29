"""Logging System: one JSON line per event, plus the report."""
import json
import os
import time

from . import config, router


def path():
    return os.path.join(config.home(), "log.jsonl")


def write(event, **fields):
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **fields}
    with open(path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def rows():
    try:
        with open(path(), encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    pass
    except OSError:
        return


def report(cfg, baseline="opus"):
    routes, runs, errors, results = [], [], 0, {}
    for r in rows():
        if r["event"] == "route":
            routes.append(r)
        elif r["event"] == "run":
            runs.append(r)
        elif r["event"] == "error":
            errors += 1
        elif r["event"] == "result":
            results[r["prompt_id"]] = r["outcome"]
    # A session can log the same turn or agent more than once; the last row has the full total.
    runs = list({r["key"]: r for r in runs}.values())
    if not routes and not runs:
        return "No activity logged yet."
    out = [f"Tasks routed: {len(routes)}   by level: " + "  ".join(
        f"L{l}={sum(r['level'] == l for r in routes)}" for l in (1, 2, 3, 4))]
    out.append(f"Delegated: {sum(r['action'] != 'inline' for r in routes)}   "
               f"Escalations: {sum(bool(r.get('escalated')) for r in runs)}   Hook errors: {errors}")
    if results:
        out.append("Results: " + "  ".join(f"{k}={list(results.values()).count(k)}" for k in sorted(set(results.values()))))
    out.append(f"\n{'model':8}{'runs':>6}{'input':>10}{'output':>9}{'cache rd':>11}{'cache wr':>10}{'USD':>10}")
    spent = would = 0.0
    prices = cfg["prices_per_mtok"]
    for fam in prices:
        mine = [r for r in runs if router.family(r.get("model")) == fam]
        if not mine:
            continue
        t = {k: sum(r["tokens"][k] for r in mine) for k in ("input", "output", "cache_read", "cache_write")}
        usd = sum(r["usd"] for r in mine)
        out.append(f"{fam:8}{len(mine):>6}{t['input']:>10}{t['output']:>9}{t['cache_read']:>11}{t['cache_write']:>10}{usd:>10.4f}")
        p, b = prices[fam], prices[baseline]
        at = lambda q: t["input"] * q["in"] + t["output"] * q["out"] + t["cache_read"] * q["cache_read"] + t["cache_write"] * q["in"] * 1.25
        spent += usd
        would += usd * at(b) / at(p) if at(p) else 0
    out.append(f"\nSpent ${spent:.4f}. Same tokens at {baseline} prices: ${would:.4f} "
               f"({(1 - spent / would) * 100 if would else 0:.0f}% less).")
    out.append("Estimate at list prices; it assumes the other model would use the same tokens.")
    return "\n".join(out)
