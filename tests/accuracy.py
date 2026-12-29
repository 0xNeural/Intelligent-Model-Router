"""Classifier accuracy on labelled prompts. Level 0 means "do not route".

`--triage` adds the real Haiku second opinion (costs about $0.0002 per uncertain prompt).
"""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from imr import config, runner
from imr.classifier import classify


def predict(text, cfg):
    task = classify(text)
    if task and cfg:
        task = runner.triage(text, task, cfg)
    return task["level"] if task else 0


if __name__ == "__main__":
    cfg = config.load() if "--triage" in sys.argv else None
    for name, rows in json.load(open(os.path.join(HERE, "prompts.json"), encoding="utf-8")).items():
        start = time.time()
        with ThreadPoolExecutor(6) as pool:
            got = list(pool.map(lambda r: predict(r[1], cfg), rows))
        diff = [g - w for g, (w, _) in zip(got, rows)]
        for d, g, (w, text) in zip(diff, got, rows):
            if d:
                print(f"  want {w} got {g}: {text}")
        print(f"{name}: exact {diff.count(0)}/{len(rows)} ({diff.count(0) / len(rows):.0%}), "
              f"too low {sum(d < 0 for d in diff)}, too high {sum(d > 0 for d in diff)}, {time.time() - start:.1f}s")
