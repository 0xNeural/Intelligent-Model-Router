"""Claude Code hook adapter. Fails open: an IMR error never blocks the session."""
import json
import os
import re
import sys
import time

from . import classifier, config, context, escalation, log, optimizer, router, runner

PREFIX = "imr:"
SKILL = "/imr:intelligent-model-router"
COMMANDS = {"", "report", "doctor", "config", "verify"}


def level_of(agent_type, cfg):
    name = (agent_type or "").removeprefix(PREFIX) if (agent_type or "").startswith(PREFIX) else None
    return next((int(l) for l, c in cfg["levels"].items() if c["name"] == name), None)


def out(event, **fields):
    return {"hookSpecificOutput": {"hookEventName": event, **fields}}


def on_prompt(d, cfg):
    text = d.get("prompt", "")
    if text.startswith("<task-notification>"):
        return on_background_result(d, cfg)
    explicit = text.startswith(SKILL)
    if explicit:
        text = text[len(SKILL):].strip()
        if text.split(" ")[0] in COMMANDS:
            return None
    elif cfg["mode"] != "auto" or text.lstrip()[:1] in ("/", "<", "!", "#"):
        return None
    task = classifier.classify(text, cfg["keywords"])
    if not task:
        return None
    task = runner.triage(text, task, cfg)
    here = context.session_model(d.get("transcript_path", ""))
    has_check = bool(config.verify_command(cfg, d.get("cwd", "."))[0])
    action, level, model = router.decide(task, here, cfg, has_check)
    log.write("route", session=d.get("session_id"), prompt_id=d.get("prompt_id"),
              task=text[:cfg["log"]["task_chars"]], level=task["level"], action=action,
              model=model or "session", trial=level == 0, reasons=task["reasons"], confidence=task["confidence"])
    config.write_json(context.state_path(d.get("prompt_id")), {"task": text[:2000], "target": task["level"], "attempts": []})
    if action == "inline":
        return None
    name = cfg["levels"][str(level)]["name"]
    unless = (f" If you already run on {router.family(model) or model} or a stronger model, do it yourself instead."
              if action == "delegate_if_weaker" else "")
    return out("UserPromptSubmit", additionalContext=(
        f"[IMR] L{task['level']} ({', '.join(task['reasons'])}). Before reading any file, make one foreground call: "
        f"Agent(subagent_type=\"{PREFIX}{name}\", run_in_background=false), no model argument, with a short "
        f"self-contained prompt (goal, known paths, constraints).{unless} Then relay its result in 1-3 lines "
        "without redoing or re-checking it. Do it yourself only if the task depends on this conversation."))


def on_pre_tool(d, cfg):
    tool_input = d.get("tool_input") or {}
    if d.get("tool_name") == "Read":
        level = level_of(d.get("agent_type"), cfg)
        reason = level is not None and optimizer.check_read(tool_input, d.get("agent_id"), level, cfg)
        return out("PreToolUse", permissionDecision="deny", permissionDecisionReason=reason) if reason else None

    level = level_of(tool_input.get("subagent_type"), cfg)
    if level is None:
        return None
    state = config.read_json(context.state_path(d.get("prompt_id")))
    attempts = state.get("attempts", [])
    if attempts and attempts[-1]["outcome"] != "ok" and escalation.next_step(attempts, cfg, state.get("target", 2))[0] == "stop":
        return out("PreToolUse", permissionDecision="deny", permissionDecisionReason=(
            "[IMR] Escalation limit reached. Stop and tell the user what is still failing."))
    model = router.resolve(level, cfg)
    declared = config.read_json(os.path.join(config.ROOT, "config", "default.json"))["levels"][str(level)]["models"][-1]
    if model and model != tool_input.get("model", declared):
        return out("PreToolUse", updatedInput={**tool_input, "model": model})
    return None


def on_agent_start(d, cfg):
    note = config.read_json(context.state_path(d.get("prompt_id"))).get("handoff")
    return out("SubagentStart", additionalContext=note) if note else None


def on_agent_stop(d, cfg):
    level = level_of(d.get("agent_type"), cfg)
    if level is None:
        return None
    path = context.state_path(d.get("prompt_id"))
    state = config.read_json(path)
    attempts = state.setdefault("attempts", [])
    report = d.get("last_assistant_message") or ""
    info = context.digest(d.get("agent_transcript_path", ""), cfg)
    outcome, check = "ok", ""
    if escalation.status(report) == "blocked" or (
            not escalation.status(report) and info["turns"] >= cfg["levels"][str(level)]["max_turns"]):
        outcome = "blocked"
    elif info["tools"] & {"Edit", "Write", "Bash"}:
        command, root = config.verify_command(cfg, d.get("cwd", "."))
        if command:
            ok, check = escalation.verify(command, root, cfg["verify_timeout_s"])
            outcome = "ok" if ok else "failed"
            check = f"$ {command}\n{check}"
    if outcome == "failed":
        state["check"] = check
    before = [a["level"] for a in attempts]
    attempts.append({"level": level, "outcome": outcome, "usd": info["usd"]})
    action, _, reason = escalation.next_step(attempts, cfg, state.get("target", 2))
    if action != "retry":
        log.write("run", key=d.get("agent_id"), scope="agent", prompt_id=d.get("prompt_id"), level=level,
                  model=info["model"], tokens=info["tokens"], usd=info["usd"], turns=info["turns"],
                  outcome=outcome, escalated=bool(before and min(before) < level), errors=info["errors"][-3:])
        state["last"] = d.get("agent_id")
        config.write_json(context.state_path(f"agent-{d.get('agent_id')}"), {"prompt_id": d.get("prompt_id")})
        if outcome != "ok":
            state["handoff"] = context.handoff(
                state.get("task", ""), info["files"], report, info["errors"], state.get("check", ""),
                [f"L{a['level']} {a['outcome']}" for a in attempts])
        try:
            os.remove(os.path.join(config.home(), "state", f"reads-{d.get('agent_id')}"))
        except OSError:
            pass
    config.write_json(path, state)
    if action == "retry":
        # The cheap agent still has everything in context: one more try costs little.
        return {"decision": "block", "reason": "[IMR] The project check fails. If your change caused it, fix it once; otherwise report blocked.\n"
                + context.tail(check, 900)}
    return None


def on_agent_result(d, cfg):
    if level_of((d.get("tool_input") or {}).get("subagent_type"), cfg) is None:
        return None
    state = config.read_json(context.state_path(d.get("prompt_id")))
    response = d.get("tool_response")
    if not isinstance(response, dict) or response.get("agentId") != state.get("last"):
        return None
    text = verdict(state, cfg)
    return out("PostToolUse", additionalContext=text) if text else None


def on_background_result(d, cfg):
    """Claude Code moves long agents to the background; their result arrives as a new prompt."""
    agent = re.search(r"<task-id>([\w-]+)</task-id>", d.get("prompt", ""))
    origin = agent and config.read_json(context.state_path(f"agent-{agent.group(1)}")).get("prompt_id")
    if not origin:
        return None
    state = config.read_json(context.state_path(origin))
    config.write_json(context.state_path(d.get("prompt_id")), state)
    text = verdict(state, cfg)
    return out("UserPromptSubmit", additionalContext=text) if text else None


def verdict(state, cfg):
    """What the session must do after a delegated attempt; None when it succeeded."""
    if not state.get("attempts") or state["attempts"][-1]["outcome"] == "ok":
        return None
    action, level, reason = escalation.next_step(state["attempts"], cfg, state.get("target", 2))
    model = None
    if action == "escalate":
        level, model = router.resolve_up(level, cfg)
    if not model:
        return f"[IMR] Not solved ({reason}). Do not delegate again; tell the user what fails."
    name = cfg["levels"][str(level)]["name"]
    return (f"[IMR] Not solved ({reason}). Escalate once: Agent(subagent_type=\"{PREFIX}{name}\", run_in_background=false) "
            "with the same goal in one or two sentences. Findings so far are handed over automatically.")


def on_stop(d, cfg):
    info = context.digest(d.get("transcript_path", ""), cfg, since_prompt=d.get("prompt_id"))
    if info["turns"]:
        log.write("run", key=d.get("prompt_id"), scope="session", prompt_id=d.get("prompt_id"),
                  model=info["model"], tokens=info["tokens"], usd=info["usd"], turns=info["turns"])
    attempts = config.read_json(context.state_path(d.get("prompt_id"))).get("attempts")
    if attempts:
        log.write("result", prompt_id=d.get("prompt_id"), outcome=attempts[-1]["outcome"],
                  escalations=len({a["level"] for a in attempts}) - 1)
    state = os.path.join(config.home(), "state")
    if os.path.isdir(state):
        for f in os.scandir(state):
            if time.time() - f.stat().st_mtime > 86400:
                os.remove(f.path)
    return None


HANDLERS = {
    "UserPromptSubmit": on_prompt, "PreToolUse": on_pre_tool, "SubagentStart": on_agent_start,
    "SubagentStop": on_agent_stop, "PostToolUse": on_agent_result, "Stop": on_stop,
}


def main(_argv=None):
    if os.environ.get("IMR_OFF"):
        return 0
    try:
        d = json.load(sys.stdin)
        cfg = config.load(d.get("cwd"))
        if cfg["mode"] != "off":
            result = HANDLERS[d["hook_event_name"]](d, cfg)
            if result:
                print(json.dumps(result))
    except Exception as e:  # fail open
        try:
            log.write("error", where="hook", detail=f"{type(e).__name__}: {e}"[:300])
        except Exception:
            pass
    return 0
