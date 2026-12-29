"""Context Manager: reads transcripts and writes the compact handoff."""
import json
import os
import re

from . import config, router


def entries(path):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    pass
    except OSError:
        return


def session_model(path):
    """Model of the last main-thread reply, reading only the end of the transcript."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 262144))
            tail = f.read().decode("utf-8", "ignore")
    except OSError:
        return None
    found = [m for m in re.findall(r'"model":"(claude-[^"]+)"', tail)]
    return found[-1] if found else None


def digest(path, cfg, since_prompt=None):
    """Sum usage (one entry per API message id) and collect files and errors."""
    usage, files, errors, tools, model = {}, [], [], set(), None
    active = since_prompt is None
    for e in entries(path):
        if since_prompt and e.get("promptId"):
            active = e["promptId"] == since_prompt
        msg = e.get("message")
        if not active or not isinstance(msg, dict):
            continue
        if msg.get("usage") and msg.get("id") and family_ok(msg.get("model")):
            usage[msg["id"]] = (msg["model"], msg["usage"])
            model = msg["model"]
        for c in msg["content"] if isinstance(msg.get("content"), list) else []:
            if c.get("type") == "tool_use":
                tools.add(c["name"])
                p = (c.get("input") or {}).get("file_path")
                if p and p not in files:
                    files.append(p)
            elif c.get("type") == "tool_result" and c.get("is_error"):
                text = c.get("content")
                if isinstance(text, list):
                    text = " ".join(x.get("text", "") for x in text)
                errors.append(tail(str(text), 300))
    total = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    usd = 0.0
    for m, u in usage.values():
        total["input"] += u.get("input_tokens", 0)
        total["output"] += u.get("output_tokens", 0)
        total["cache_read"] += u.get("cache_read_input_tokens", 0)
        total["cache_write"] += u.get("cache_creation_input_tokens", 0)
        usd += router.cost(m, u, cfg)
    return {"model": model, "turns": len(usage), "tokens": total, "usd": round(usd, 6),
            "files": files, "errors": errors, "tools": tools}


def family_ok(model):
    return router.family(model) is not None


def tail(text, n):
    text = (text or "").strip()
    return text if len(text) <= n else "..." + text[-n:]


def handoff(goal, files, report, errors, verify_output, attempts):
    """Structured summary, about 600 tokens at most, for the next model."""
    lines = [
        "[IMR handoff] A cheaper model already tried. Do not repeat its analysis.",
        f"GOAL: {goal[:500]}",
        f"FILES: {', '.join(files[:10]) or 'none identified'}",
        f"PREVIOUS REPORT: {tail(report, 700) or 'none'}",
        f"ATTEMPTS: {', '.join(attempts)}",
    ]
    if errors:
        lines.append("ERRORS: " + " | ".join(tail(e, 160) for e in errors[-2:]))
    if verify_output:
        lines.append("FAILING CHECK:\n" + tail(verify_output, 700))
    lines.append("STATE: earlier edits are still in the working tree; check `git diff` before editing.")
    lines.append("NEXT: find the root cause the previous attempt missed, fix it, run the check once.")
    return "\n".join(lines)


def state_path(key):
    return os.path.join(config.home(), "state", re.sub(r"[^\w-]", "_", str(key)) + ".json")
