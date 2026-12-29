"""Command line: run, classify, report, doctor, config, verify."""
import argparse
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import classifier, config, log, router, runner


def main(argv=None):
    p = argparse.ArgumentParser(prog="imr.py", description="Use the cheapest capable model, escalate only when necessary.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a task with claude -p on the routed model")
    r.add_argument("task")
    r.add_argument("--level", type=int, choices=(1, 2, 3, 4))
    r.add_argument("--verify", help="command that must exit 0")
    r.add_argument("--json", action="store_true")
    r.add_argument("--claude-args", nargs=argparse.REMAINDER, default=[], help="everything after this goes to claude")
    c = sub.add_parser("classify", help="show the routing decision")
    c.add_argument("task")
    sub.add_parser("report", help="cost and routing summary")
    sub.add_parser("doctor", help="probe each configured model with one tiny real request")
    sub.add_parser("config", help="show the effective configuration")
    v = sub.add_parser("verify", help="set the check command for the current project")
    v.add_argument("command", nargs="+")
    a = p.parse_args(argv)
    cwd = os.getcwd()
    cfg = config.load(cwd)

    if a.cmd == "report":
        print(log.report(cfg))
    elif a.cmd == "config":
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        print(f"\nUser file: {config.user_file()}\nProject file: {os.path.join(cwd, '.claude', 'imr.json')}")
    elif a.cmd == "verify":
        command = " ".join(a.command)
        config.set_verify(cwd, command)
        print(f"Check for {os.path.realpath(cwd)}: {command}")
    elif a.cmd == "classify":
        task = classifier.classify(a.task, cfg["keywords"])
        if task:
            task = runner.triage(a.task, task, cfg)
            task["run_level"], task["model"] = router.resolve_up(task["level"], cfg)
            task["trial"] = router.trial(task, bool(config.verify_command(cfg, cwd)[0]), cfg)
        print(json.dumps(task or {"level": None, "reasons": ["nothing to route"]}, ensure_ascii=False))
    elif a.cmd == "doctor":
        return doctor(cfg)
    elif a.cmd == "run":
        task = classifier.classify(a.task, cfg["keywords"]) or {"level": 1, "reasons": ["no signal"], "confidence": "high", "question": False}
        if not a.level:
            task = runner.triage(a.task, task, cfg)
        level = a.level or task["level"]
        verify = a.verify or config.verify_command(cfg, cwd)[0]
        res = runner.run(a.task, level, ["set by --level"] if a.level else task["reasons"], cfg, cwd, verify,
                         a.claude_args, trial=not a.level and bool(router.trial(task, bool(verify), cfg)), say=(lambda *_: None) if a.json else print)
        if a.json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(res["result"])
            print(f"[IMR] {res['outcome']}  ${res.get('usd', 0):.4f}  {len(res['attempts'])} attempt(s)")
        return 0 if res["outcome"] == "ok" else 1
    return 0


def doctor(cfg):
    print(subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip())
    models = sorted({m for c in cfg["levels"].values() for m in c["models"]}, key=lambda m: router.RANK.get(router.family(m), 9))
    with ThreadPoolExecutor(4) as pool:
        for model, (data, outcome) in zip(models, pool.map(runner.probe, models)):
            real = ", ".join(data.get("modelUsage") or {})
            # An outage or a login problem says nothing about the model, so it is not recorded.
            if outcome in ("ok", "unavailable"):
                router.mark(model, outcome == "ok", real or str(data.get("result")))
            print(f"{model:8} {outcome:12} {real or data.get('result')}  ${data.get('total_cost_usd') or 0:.4f}")
    for lvl, c in cfg["levels"].items():
        real_level, model = router.resolve_up(int(lvl), cfg)
        print(f"{'L' + lvl if lvl != '0' else '--'} {c['name']:9} -> {model or 'NONE'}" + (f" (via L{real_level})" if real_level != int(lvl) else ""))
    return 0
