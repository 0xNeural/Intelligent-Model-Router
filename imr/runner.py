"""External orchestration: runs `claude -p` on the chosen model, checks, escalates."""
import json
import os
import subprocess
import time

from . import config, context, escalation, log, router


def rules():
    """The agents' prompt, shared so CLI and session behave the same."""
    with open(os.path.join(config.ROOT, "agents", "standard.md"), encoding="utf-8") as f:
        return f.read().split("---\n", 2)[2].strip()


def call(prompt, model, level, cfg, cwd, resume=None, verify=None, extra=()):
    c, cli = cfg["levels"][str(level)], cfg["cli"]
    cmd = ["claude", "-p", prompt, "--model", model, "--effort", c["effort"], "--output-format", "json",
           "--max-turns", str(c["max_turns"]), "--max-budget-usd", str(c["max_usd"]),
           "--permission-mode", cli["permission_mode"], "--append-system-prompt", rules()]
    if cli["tools"]:
        cmd += ["--tools", cli["tools"]]
    if cli["strict_mcp"]:
        cmd.append("--strict-mcp-config")
    if verify:
        cmd += ["--allowedTools", f"Bash({verify})"]
    if resume:
        cmd += ["--resume", resume]
    try:
        r = subprocess.run(cmd + list(extra), cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=cli["timeout_s"], env={**os.environ, "IMR_OFF": "1"})
        data = json.loads(r.stdout)
        return data[-1] if isinstance(data, list) else data
    except FileNotFoundError:
        return {"is_error": True, "result": "claude CLI not found on PATH"}
    except subprocess.TimeoutExpired:
        return {"is_error": True, "subtype": "error_max_turns", "result": "timed out"}
    except ValueError:
        return {"is_error": True, "result": (r.stderr or r.stdout)[-400:]}


def judge(res):
    """Map a CLI result to an outcome, before the objective check."""
    text = str(res.get("result") or "")
    if str(res.get("subtype", "")).startswith("error_max"):
        return "blocked"
    if res.get("is_error"):
        low = text.lower()
        refused = "usage credits" in low or ("model" in low and any(
            w in low for w in ("not available", "not found", "may not exist", "not have access", "not supported")))
        return "unavailable" if refused else "infra"
    if escalation.status(text) == "blocked":
        return "permission" if res.get("permission_denials") else "blocked"
    return "ok"


def tokens(res):
    t = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for u in (res.get("modelUsage") or {}).values():
        t["input"] += u["inputTokens"]
        t["output"] += u["outputTokens"]
        t["cache_read"] += u["cacheReadInputTokens"]
        t["cache_write"] += u["cacheCreationInputTokens"]
    return t


def run(task, level, reasons, cfg, cwd, verify=None, extra=(), say=print, trial=False):
    """`level` is the classified level; with `trial` the cheapest model goes first."""
    target, level = level, 0 if trial else level
    key = f"cli-{os.getpid()}-{int(time.time())}"
    log.write("route", prompt_id=key, task=task[:cfg["log"]["task_chars"]], level=target, action="cli",
              model=router.resolve_up(level, cfg)[1], trial=trial, reasons=reasons)
    attempts, prompt, resume = [], task, None
    seen_usd, seen, check = 0, {}, ""
    while True:
        if level == 0 and not router.resolve(0, cfg):
            level = target
        level, model = router.resolve_up(level, cfg)
        if not model:
            return {"outcome": "infra", "result": "no model available: run `imr.py doctor`", "attempts": attempts}
        say(f"[IMR] {'trial' if level == 0 else f'L{level}'} -> {model}{' (retry)' if resume else ''}")
        res = call(prompt, model, level, cfg, cwd, resume, verify, extra)
        outcome, report = judge(res), str(res.get("result") or "")
        if outcome == "unavailable":
            router.mark(model, False, report)
            resume = None
            continue
        if outcome == "permission" and verify:
            outcome = "blocked"  # a denied side command is not the cause while there is a check to pass
        if outcome == "ok" and verify:
            ok, check = escalation.verify(verify, cwd, cfg["verify_timeout_s"])
            outcome = "ok" if ok else "failed"
            check = f"$ {verify}\n{check}"
        # The CLI reports session totals, so a resumed attempt includes the previous one.
        total_usd, total = res.get("total_cost_usd") or 0, tokens(res)
        usd = total_usd - (seen_usd if resume else 0)
        used = {k: v - (seen[k] if resume else 0) for k, v in total.items()}
        seen_usd, seen = total_usd, total
        escalated = any(a["level"] < level for a in attempts)
        attempts.append({"level": level, "model": model, "outcome": outcome, "usd": usd, "tokens": used})
        log.write("run", key=f"{key}-{len(attempts)}", scope="cli", prompt_id=key, level=level, model=model,
                  tokens=used, usd=usd, turns=res.get("num_turns"), outcome=outcome, escalated=escalated,
                  errors=[report[-300:]] if outcome not in ("ok", "failed") else [])
        action, next_level, reason = escalation.next_step(attempts, cfg, target)
        if action == "stop":
            log.write("result", prompt_id=key, outcome=outcome, escalations=len({a["level"] for a in attempts}) - 1)
            return {"outcome": outcome, "reason": reason, "result": report, "attempts": attempts,
                    "usd": round(sum(a["usd"] for a in attempts), 6)}
        if action == "retry":
            resume = res.get("session_id")
            prompt = "The check fails. Fix it once, then report.\n" + context.tail(check, 900)
            continue
        level, resume = next_level, None
        prompt = task + "\n\n" + context.handoff(
            task, changed(cwd), report, [], check, [f"L{a['level']} {a['outcome']}" for a in attempts])


def changed(cwd):
    r = subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True, text=True)
    return [l[3:] for l in r.stdout.splitlines()] if r.returncode == 0 else []


def small_call(prompt, system, model, timeout):
    """One reply with no tools and a minimal system prompt (about 1.2K tokens)."""
    r = subprocess.run(["claude", "-p", prompt, "--model", model, "--effort", "low", "--tools", "",
                        "--strict-mcp-config", "--setting-sources", "", "--system-prompt", system,
                        "--no-session-persistence", "--output-format", "json"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                       cwd=config.home(), env={**os.environ, "IMR_OFF": "1"})
    data = json.loads(r.stdout)
    return data[-1] if isinstance(data, list) else data


def probe(model):
    """One minimal real request: the only reliable way to know the account can use a model."""
    data = small_call("Reply OK", "Reply OK", model, 120)
    return data, judge(data)


TRIAGE = """Rate the difficulty of a coding request. Reply with one digit only. Do not answer the request.
1 = trivial: text, style value, rename, delete a line, short question
2 = standard: a component, a function, a small feature, tests, a script
3 = complex: debugging, external API, database, security, performance, infrastructure, large refactor or upgrade
4 = expert: bugs that are intermittent or hard to reproduce, multi-agent or distributed design, critical architecture decisions"""


def triage(text, task, cfg):
    """Second opinion from the cheapest model, only where the free rules are weak. Keeps the rules on any error."""
    t = cfg["triage"]
    if not t["model"] or task["confidence"] == "high":
        return task
    try:
        data = small_call(f"<request>\n{text[:1500]}\n</request>", TRIAGE, t["model"], t["timeout_s"])
        digit = str(data.get("result", "")).strip()[:1]
        log.write("run", key=f"triage-{time.time_ns()}", scope="triage", model=t["model"], tokens=tokens(data),
                  usd=data.get("total_cost_usd") or 0, turns=1)
        if digit in ("1", "2", "3", "4") and not data.get("is_error"):
            return {**task, "level": int(digit), "reasons": [f"triage by {t['model']}"], "confidence": "triaged"}
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        log.write("error", where="triage", detail=type(e).__name__)
    return task
