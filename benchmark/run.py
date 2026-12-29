#!/usr/bin/env python3
"""Real benchmark: the same 7 tasks, one after the other, in each setup. Spends real tokens.

usage: run.py [--reps 3] [--arms opus,imr-opus,...] [--out results.json]
Each setup works in its own copy of project/. Tasks share one session (as a person would),
except `imr-cli`, which starts one process per task.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TASKS = json.load(open(os.path.join(HERE, "tasks.json"), encoding="utf-8"))
SUITE = "python3 -m unittest -q"
TOOLS = "Read Edit Write Bash Grep Glob Agent"
ARMS = {  # name: (session model, IMR active)
    "opus": ("opus", False), "sonnet": ("sonnet", False), "haiku": ("haiku", False),
    "imr-opus": ("opus", True), "imr-haiku": ("haiku", True), "imr-cli": (None, True),
}


def load(text):
    d = json.loads(text)
    return d[-1] if isinstance(d, list) else d


def usage(by_model):
    t = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for u in by_model.values():
        for k, f in zip(t, ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")):
            t[k] += u[f]
    return t


def one(arm, rep, work):
    base = os.path.join(work, f"{arm}-{rep}")
    cwd = os.path.join(base, "project")
    shutil.copytree(os.path.join(HERE, "project"), cwd, ignore=shutil.ignore_patterns("__pycache__"))
    git = ["git", "-c", "user.name=b", "-c", "user.email=b@b"]
    for c in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "start"]):
        subprocess.run(git + c, cwd=cwd, check=True)
    model, imr = ARMS[arm]
    env = {**os.environ, "IMR_HOME": os.path.join(base, "imr"), "PYTHONDONTWRITEBYTECODE": "1"}
    if imr:
        cli = [sys.executable, os.path.join(ROOT, "imr.py")]
        subprocess.run(cli + ["verify", SUITE], cwd=cwd, env=env, check=True, stdout=subprocess.DEVNULL)
    rows, session = [], None
    seen, seen_tok = 0, None  # --resume reports session totals, so take differences
    for task in TASKS:
        start = time.time()
        if arm == "imr-cli":
            r = subprocess.run(cli + ["run", task["prompt"], "--json", "--claude-args", "--allowedTools", TOOLS],
                               cwd=cwd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
            d = load(r.stdout)
            triage = [json.loads(l) for l in open(os.path.join(base, "imr", "log.jsonl")) if '"triage"' in l]
            cost = d["usd"] + sum(t["usd"] for t in triage if t.get("scope") == "triage") - sum(x["triage"] for x in rows)
            tok = {k: sum(a["tokens"][k] for a in d["attempts"]) for k in ("input", "output", "cache_read", "cache_write")}
            extra = {"triage": cost - d["usd"], "models": [f"L{a['level']}:{a['model']}:{a['outcome']}" for a in d["attempts"]]}
        else:
            cmd = ["claude", "-p", task["prompt"], "--model", model, "--output-format", "json", "--strict-mcp-config",
                   "--permission-mode", "acceptEdits", "--allowedTools", TOOLS]
            cmd += ["--plugin-dir", ROOT] if imr else []
            cmd += ["--resume", session] if session else []
            d = load(subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout)
            session = d["session_id"]
            total, total_tok = d["total_cost_usd"], usage(d["modelUsage"])
            cost = total - seen
            tok = {k: v - (seen_tok[k] if seen_tok else 0) for k, v in total_tok.items()}
            seen, seen_tok = total, total_tok
            extra = {"session_total": total, "models": sorted(d["modelUsage"])}
        ok = subprocess.run([sys.executable, os.path.join(HERE, "checks.py"), task["id"]], cwd=cwd, env=env, capture_output=True, text=True)
        rows.append({"arm": arm, "rep": rep, "task": task["id"], "level": task["level"], "pass": ok.returncode == 0,
                     "usd": cost, "tokens": tok, "seconds": round(time.time() - start, 1), "error": ok.stderr[-200:], **extra})
        print(arm, rep, task["id"], "pass" if ok.returncode == 0 else "FAIL", f"${cost:.4f}", extra["models"], flush=True)
    if arm != "imr-cli" and imr:  # plugin triage runs in the hook, outside the session total
        with open(os.path.join(base, "imr", "log.jsonl")) as f:
            log = [json.loads(l) for l in f]
        rows.append({"arm": arm, "rep": rep, "task": "(triage)", "level": 0, "pass": True, "seconds": 0,
                     "usd": sum(r["usd"] for r in log if r.get("scope") == "triage"),
                     "tokens": {k: sum(r["tokens"][k] for r in log if r.get("scope") == "triage") for k in ("input", "output", "cache_read", "cache_write")}})
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--arms", default=",".join(ARMS))
    p.add_argument("--out", default=os.path.join(HERE, "results.json"))
    p.add_argument("--work", default=os.path.join(HERE, "work"))
    a = p.parse_args()
    if os.path.exists(a.work):
        sys.exit(f"{a.work} exists: remove it first")
    jobs = [(arm, rep) for rep in range(a.reps) for arm in a.arms.split(",")]
    with ThreadPoolExecutor(6) as pool:
        rows = [r for rs in pool.map(lambda j: one(*j, a.work), jobs) for r in rs]
    with open(a.out, "w") as f:
        json.dump(rows, f, indent=1)
