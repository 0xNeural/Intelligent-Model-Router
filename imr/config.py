"""Configuration Manager: defaults < user file < project file."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# A cloned repository must not be able to run commands or loosen permissions,
# so `verify` and `cli` are honoured only in the user file.
PROJECT_KEYS = {"mode", "levels", "escalation", "triage", "trial", "read_guard", "keywords"}


def home():
    path = os.environ.get("IMR_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "imr")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def user_file():
    return os.path.join(home(), "config.json")


def load(cwd=None):
    cfg = merge(read_json(os.path.join(ROOT, "config", "default.json")), read_json(user_file()))
    project = read_json(os.path.join(cwd or os.getcwd(), ".claude", "imr.json"))
    return merge(cfg, {k: v for k, v in project.items() if k in PROJECT_KEYS})


def verify_command(cfg, cwd):
    """Verify command of the closest configured parent of cwd."""
    path = os.path.realpath(cwd)
    while True:
        if path in cfg["verify"]:
            return cfg["verify"][path], path
        parent = os.path.dirname(path)
        if parent == path:
            return None, None
        path = parent


def set_verify(cwd, command):
    data = read_json(user_file())
    data.setdefault("verify", {})[os.path.realpath(cwd)] = command
    write_json(user_file(), data)
