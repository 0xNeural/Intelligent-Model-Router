"""Escalation Engine: pure decision over the attempt history."""
import re
import subprocess

# A stronger model does not fix these, so they never escalate.
NOT_CAPABILITY = {"infra", "permission"}


def status(report):
    m = re.search(r"STATUS\W{0,4}(done|blocked)", report or "", re.I)
    return m.group(1).lower() if m else None


def next_step(attempts, cfg, target=2):
    """attempts: [{level, outcome, usd}] -> (action, level, reason).

    action is stop, retry (same level) or escalate. Always terminates: retries are
    bounded per level, escalations and spend are bounded overall, levels only go up.
    A failed trial (level 0) goes straight to `target`, the level the task was classified at.
    """
    last, rules = attempts[-1], cfg["escalation"]
    level = last["level"]
    if last["outcome"] == "ok":
        return "stop", level, "done"
    if last["outcome"] in NOT_CAPABILITY:
        return "stop", level, f"{last['outcome']} problem: a stronger model would not help"
    if sum(a.get("usd", 0) for a in attempts) >= rules["max_total_usd"]:
        return "stop", level, "max_total_usd reached"
    # "blocked" means the model itself gave up: retrying the same one is waste.
    if last["outcome"] == "failed" and sum(a["level"] == level for a in attempts) <= rules["retries_same_level"]:
        return "retry", level, "check failed"
    if level >= 4:
        return "stop", level, "already at top level"
    if len({a["level"] for a in attempts}) > rules["max_escalations"]:
        return "stop", level, "max_escalations reached"
    return "escalate", target if level == 0 else level + 1, last["outcome"]


def verify(command, cwd, timeout):
    """Run the objective check. Return (ok, output tail)."""
    try:
        r = subprocess.run(command, shell=True, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        return r.returncode == 0, r.stdout[-1500:]
    except subprocess.TimeoutExpired:
        return False, f"check timed out after {timeout}s"
