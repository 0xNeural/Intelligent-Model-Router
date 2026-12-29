"""Model Router: level -> cheapest available model, and whether delegating pays."""
import os

from . import config

RANK = {"haiku": 1, "sonnet": 2, "opus": 3, "fable": 4}


def family(model):
    return next((f for f in RANK if f in (model or "").lower()), None)


def availability():
    return config.read_json(os.path.join(config.home(), "models.json"))


def mark(model, ok, detail=""):
    data = availability()
    data[model] = {"ok": ok, "detail": detail[:200]}
    config.write_json(os.path.join(config.home(), "models.json"), data)


def resolve(level, cfg):
    """First candidate not known to be refused. Models in `needs_probe` must have passed `doctor`."""
    known = availability()
    models = cfg["levels"][str(level)]["models"]
    for m in models:
        status = known.get(m, {}).get("ok")
        if status or (status is None and family(m) not in cfg["needs_probe"]):
            return m
    return None


def resolve_up(level, cfg):
    """Like resolve(), moving to a higher level when a whole level is unavailable."""
    for lvl in range(level, 5):
        model = resolve(lvl, cfg)
        if model:
            return lvl, model
    return level, None


def trial(task, has_check, cfg):
    """Model for a cheap first attempt, or None. Needs an objective check: without one, a wrong
    result from the cheapest model could pass unnoticed."""
    if not has_check or task["question"] or not 2 <= task["level"] <= cfg["trial"]["max_level"]:
        return None
    model, planned = resolve(0, cfg), resolve_up(task["level"], cfg)[1]
    return model if model and planned and RANK.get(family(model), 3) < RANK.get(family(planned), 3) else None


def decide(task, session_model, cfg, has_check=False):
    """Return (action, level, model); action is inline, delegate or delegate_if_weaker.

    Handing work down costs the session about two turns, which measured no cheaper than doing
    it (benchmark/README.md). So work goes down only for a trial, and up when more is needed.
    """
    cheap = trial(task, has_check, cfg)
    if cheap:
        return "delegate", 0, cheap
    level, model = resolve_up(task["level"], cfg)
    here, target = RANK.get(family(session_model)), RANK.get(family(model), 3)
    if not model or target == 1 or (here and here >= target):
        return "inline", level, session_model
    return ("delegate" if here else "delegate_if_weaker"), level, model


def cost(model, usage, cfg):
    """USD at list price from a transcript/API usage object."""
    p = cfg["prices_per_mtok"].get(family(model))
    if not p:
        return 0.0
    write = usage.get("cache_creation_input_tokens", 0)
    long_ttl = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
    read, fresh = usage.get("cache_read_input_tokens", 0), usage.get("input_tokens", 0)
    usd = (fresh * p["in"] + long_ttl * p["in"] * 2 + (write - long_ttl) * p["in"] * 1.25
           + read * p["cache_read"] + usage.get("output_tokens", 0) * p["out"]) / 1e6
    return usd * p.get("over_100k", 1) if fresh + write + read > 100_000 else usd
