"""Token Optimizer: context budget enforced on Read inside IMR agents."""
import os

from . import config

BINARY = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".ipynb")


def check_read(tool_input, agent_id, level, cfg):
    """Return a denial reason, or None. Tokens are estimated as bytes / 4."""
    path = tool_input.get("file_path", "")
    if path.lower().endswith(BINARY):
        return None
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    limit = tool_input.get("limit")
    if not limit and size > cfg["read_guard"]["max_file_kb"] * 1024:
        return f"[IMR] {size // 1024} KB file: Grep for the symbol, then Read with offset/limit."
    tokens = min(size, limit * 45 if limit else size) // 4
    budget = cfg["levels"][str(level)]["budget_tokens"]
    ledger = os.path.join(config.home(), "state", f"reads-{agent_id}")
    os.makedirs(os.path.dirname(ledger), mode=0o700, exist_ok=True)
    try:
        with open(ledger) as f:
            spent = sum(int(x) for x in f.read().split())
    except OSError:
        spent = 0
    # The first read is always allowed: a budget must not make a task impossible.
    if spent and spent + tokens > budget:
        return (f"[IMR] Read budget used (~{spent} of {budget} tokens). Work with what you have, "
                "read a small range, or finish with STATUS: blocked.")
    with open(ledger, "a") as f:
        f.write(f"{tokens}\n")
    return None
