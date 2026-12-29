"""Offline tests: no model calls. `python3 -m unittest discover tests`"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imr import config, context, escalation, log, router, runner
from imr.classifier import classify

OPUS = "claude-opus-5-6"
FAKE = '''#!/usr/bin/env python3
import json, os, sys
a = sys.argv
model = a[a.index("--model") + 1]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"model": model, "resume": "--resume" in a, "prompt": a[2], "off": os.environ.get("IMR_OFF")}) + "\\n")
reply = json.loads(os.environ["FAKE_REPLIES"]).get(model, {})
if reply.get("fixes"):
    open("fixed", "w").close()
usage = {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4}
print(json.dumps({"is_error": False, "subtype": "success", "result": "STATUS: done", "session_id": "s", "total_cost_usd": 0.01,
                  "num_turns": 1, "modelUsage": {model: usage}, **reply}))
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.realpath(self.tmp.name)
        self.cwd = os.path.join(self.dir, "project")
        os.makedirs(self.cwd)
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ["IMR_HOME"] = os.path.join(self.dir, "home")
        os.environ.pop("IMR_OFF", None)
        self.user({"triage": {"model": None}})
        self.cfg = config.load(self.cwd)

    def user(self, data):
        config.write_json(config.user_file(), config.merge(config.read_json(config.user_file()), data))
        self.cfg = config.load(self.cwd)

    def events(self, name):
        return [r for r in log.rows() if r["event"] == name]


class Classifier(unittest.TestCase):
    def test_levels(self):
        for level, text in [(1, "Correggi il typo nel README"), (2, "Crea un componente React"), (3, "Integra l'API Stripe"),
                            (4, "Race condition intermittente nel worker"), (1, "Fix a typo in the database docs")]:
            self.assertEqual(classify(text)["level"], level, text)

    def test_not_routed(self):
        for text in ("ok procedi", "grazie", "", "imr:off rename x"):
            self.assertIsNone(classify(text))

    def test_force_and_keywords(self):
        self.assertEqual(classify("rename x imr:4")["level"], 4)
        self.assertEqual(classify("tocca il ledger", {"3": ["ledger"]})["level"], 3)


class Router(Base):
    def test_unprobed_fable_is_not_used(self):
        self.assertEqual(router.resolve(4, self.cfg), "opus")
        router.mark("fable", True)
        self.assertEqual(router.resolve(4, self.cfg), "fable")

    def test_unavailable_level_moves_up(self):
        router.mark("haiku", False)
        self.assertEqual(router.resolve_up(1, self.cfg), (2, "sonnet"))

    def test_decide(self):
        t = lambda l, q=False: {"level": l, "question": q}
        haiku = "claude-haiku-5-5"
        for level in (1, 2, 3, 4):  # no check: an Opus session never hands work down
            self.assertEqual(router.decide(t(level), OPUS, self.cfg)[0], "inline")
        self.assertEqual(router.decide(t(2), OPUS, self.cfg, True), ("delegate", 0, "haiku"))
        self.assertEqual(router.decide(t(3), haiku, self.cfg, True), ("delegate", 0, "haiku"))
        self.assertEqual(router.decide(t(4), haiku, self.cfg, True), ("delegate", 4, "opus"))
        self.assertEqual(router.decide(t(4), OPUS, self.cfg, True)[0], "inline")
        self.assertEqual(router.decide(t(2, True), OPUS, self.cfg, True)[0], "inline")
        router.mark("haiku", False)
        self.assertEqual(router.decide(t(2), OPUS, self.cfg, True)[0], "inline")
        router.mark("haiku", True)
        self.assertEqual(router.decide(t(3), "claude-haiku-5-5", self.cfg)[:2], ("delegate", 3))
        self.assertEqual(router.decide(t(1), None, self.cfg)[0], "inline")
        self.assertEqual(router.decide(t(3), None, self.cfg)[0], "delegate_if_weaker")

    def test_cost_matches_cli(self):
        # Real `claude -p` figures captured on 2.1.358.
        u = lambda i, o, r, w: {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": r,
                                "cache_creation_input_tokens": w, "cache_creation": {"ephemeral_1h_input_tokens": w}}
        self.assertAlmostEqual(router.cost("claude-haiku-5-5", u(2, 4, 13891, 11207), self.cfg), 0.00238251, 8)
        self.assertAlmostEqual(router.cost("claude-sonnet-5-6", u(2, 4, 13890, 11011), self.cfg), 0.045477, 6)
        self.assertAlmostEqual(router.cost(OPUS, u(2, 4, 13890, 10662), self.cfg), 0.088162, 6)


class Config(Base):
    def test_project_cannot_set_commands(self):
        os.makedirs(os.path.join(self.cwd, ".claude"))
        config.write_json(os.path.join(self.cwd, ".claude", "imr.json"),
                          {"mode": "manual", "verify": {self.cwd: "rm -rf x"}, "cli": {"permission_mode": "bypassPermissions"}})
        cfg = config.load(self.cwd)
        self.assertEqual(cfg["mode"], "manual")
        self.assertEqual(cfg["verify"], {})
        self.assertEqual(cfg["cli"]["permission_mode"], "acceptEdits")

    def test_agents_match_default_config(self):
        for c in config.read_json(os.path.join(ROOT, "config", "default.json"))["levels"].values():
            with open(os.path.join(ROOT, "agents", c["name"] + ".md")) as f:
                head = dict(re.findall(r"^(\w+): (.*)$", f.read().split("---")[1], re.M))
            self.assertEqual((head["model"], head["effort"], head["maxTurns"]),
                             (c["models"][-1], c["effort"], str(c["max_turns"])))


class Escalation(Base):
    def step(self, *attempts):
        return escalation.next_step([{"level": l, "outcome": o, "usd": 0.1} for l, o in attempts], self.cfg)[:2]

    def test_rules(self):
        self.assertEqual(self.step((1, "ok")), ("stop", 1))
        self.assertEqual(self.step((1, "failed")), ("retry", 1))
        self.assertEqual(self.step((1, "failed"), (1, "failed")), ("escalate", 2))
        self.assertEqual(self.step((1, "blocked")), ("escalate", 2))
        self.assertEqual(self.step((1, "infra")), ("stop", 1))
        self.assertEqual(self.step((4, "blocked")), ("stop", 4))

    def test_always_terminates(self):
        for start in (1, 2, 3, 4):
            for bad in ("failed", "blocked"):
                level, attempts, action = start, [], None
                while action != "stop":
                    attempts.append({"level": level, "outcome": bad, "usd": 0})
                    action, level, _ = escalation.next_step(attempts, self.cfg)
                    self.assertLessEqual(len(attempts), 6)

    def test_spend_cap(self):
        a = [{"level": 1, "outcome": "failed", "usd": 99}]
        self.assertEqual(escalation.next_step(a, self.cfg)[0], "stop")


class Hooks(Base):
    def hook(self, event, **fields):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "imr.py"), "hook"], capture_output=True, text=True,
                           input=json.dumps({"hook_event_name": event, "cwd": self.cwd, "prompt_id": "p1", "session_id": "s", **fields}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def transcript(self, model=OPUS, text="STATUS: done", tool="Edit"):
        path = os.path.join(self.dir, "t.jsonl")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "user", "promptId": "p1", "message": {"role": "user", "content": "x"}}) + "\n")
            u = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 0}
            for block in ({"type": "tool_use", "name": tool, "input": {"file_path": "/a.py"}}, {"type": "text", "text": text}):
                # Two lines, one API message: usage must be counted once.
                f.write(json.dumps({"type": "assistant", "message": {"id": "m1", "model": model, "usage": u, "content": [block]}},
                                   separators=(",", ":")) + "\n")
        return path

    def stop_agent(self, text, name="simple", agent="a1"):
        return self.hook("SubagentStop", agent_type="imr:" + name, agent_id=agent, last_assistant_message=text,
                         agent_transcript_path=self.transcript("claude-haiku-5-5", text))

    def agent_result(self, name="simple", agent="a1"):
        return self.hook("PostToolUse", tool_name="Agent", tool_input={"subagent_type": "imr:" + name}, tool_response={"agentId": agent})

    def test_directive(self):
        r = self.hook("UserPromptSubmit", prompt="Crea un componente React", transcript_path=self.transcript("claude-haiku-5-5"))
        self.assertIn("imr:standard", r["hookSpecificOutput"]["additionalContext"])
        self.assertLess(len(r["hookSpecificOutput"]["additionalContext"]), 520)
        self.assertEqual(self.events("route")[0]["level"], 2)

    def test_silent_when_inline_or_chat(self):
        self.assertIsNone(self.hook("UserPromptSubmit", prompt="Integra l'API Stripe", transcript_path=self.transcript()))
        self.assertIsNone(self.hook("UserPromptSubmit", prompt="ok procedi"))
        self.assertIsNone(self.hook("UserPromptSubmit", prompt="/compact"))

    def test_escalation_flow_and_limit(self):
        self.hook("UserPromptSubmit", prompt="Correggi il typo nel README", transcript_path=self.transcript())
        for name, nxt in (("simple", "imr:standard"), ("standard", "imr:complex"), ("complex", None)):
            self.assertIsNone(self.stop_agent("STATUS: blocked\nNOTES: tried X", name, name))
            text = self.agent_result(name, name)["hookSpecificOutput"]["additionalContext"]
            self.assertIn(nxt or "Do not delegate again", text)
        note = self.hook("SubagentStart", agent_type="imr:complex")["hookSpecificOutput"]["additionalContext"]
        for part in ("GOAL: Correggi", "/a.py", "tried X", "L1 blocked", "STATE:", "NEXT:"):
            self.assertIn(part, note)
        denied = self.hook("PreToolUse", tool_name="Agent", tool_input={"subagent_type": "imr:expert"})
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")
        self.hook("Stop", transcript_path=self.transcript())
        self.assertEqual(self.events("result")[0]["escalations"], 2)

    def test_trial_escalates_to_classified_level(self):
        config.set_verify(self.cwd, "echo BOOM; exit 1")
        r = self.hook("UserPromptSubmit", prompt="Integra l'API Stripe", transcript_path=self.transcript())
        self.assertIn("imr:trial", r["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.stop_agent("STATUS: done", "trial")["decision"], "block")
        self.assertIsNone(self.stop_agent("STATUS: done", "trial"))
        self.assertIn("imr:complex", self.agent_result("trial")["hookSpecificOutput"]["additionalContext"])
        note = self.hook("SubagentStart", agent_type="imr:complex")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("$ echo BOOM; exit 1", note)

    def test_background_agent_still_escalates(self):
        self.hook("UserPromptSubmit", prompt="Crea un componente React", transcript_path=self.transcript("claude-haiku-5-5"))
        self.stop_agent("STATUS: blocked", "standard", "bg1")
        note = "<task-notification>\n<task-id>bg1</task-id>\n</task-notification>"
        r = self.hook("UserPromptSubmit", prompt=note, prompt_id="p2")
        self.assertIn("imr:complex", r["hookSpecificOutput"]["additionalContext"])
        self.assertIn("handoff", self.hook("SubagentStart", agent_type="imr:complex", prompt_id="p2")["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.hook("UserPromptSubmit", prompt=note.replace("bg1", "other"), prompt_id="p3"))

    def test_verify_retries_once_then_escalates(self):
        config.set_verify(self.cwd, "echo BOOM; exit 1")
        first = self.stop_agent("STATUS: done")
        self.assertEqual(first["decision"], "block")
        self.assertIn("BOOM", first["reason"])
        self.assertIsNone(self.stop_agent("STATUS: done"))
        self.assertIn("imr:standard", self.agent_result()["hookSpecificOutput"]["additionalContext"])
        self.assertEqual([r["outcome"] for r in self.events("run")], ["failed"])

    def test_success_is_silent_and_counts_tokens_once(self):
        self.assertIsNone(self.stop_agent("STATUS: done"))
        self.assertIsNone(self.agent_result())
        self.assertEqual(self.events("run")[0]["tokens"], {"input": 10, "output": 5, "cache_read": 100, "cache_write": 0})

    def test_model_is_enforced(self):
        r = self.hook("PreToolUse", tool_name="Agent", tool_input={"subagent_type": "imr:simple", "prompt": "x", "model": "opus"})
        self.assertEqual(r["hookSpecificOutput"]["updatedInput"], {"subagent_type": "imr:simple", "prompt": "x", "model": "haiku"})
        self.assertIsNone(self.hook("PreToolUse", tool_name="Agent", tool_input={"subagent_type": "imr:simple", "prompt": "x"}))
        self.assertIsNone(self.hook("PreToolUse", tool_name="Agent", tool_input={"subagent_type": "Explore", "model": "opus"}))

    def test_read_budget(self):
        small, big = os.path.join(self.cwd, "s"), os.path.join(self.cwd, "b")
        for path, size in ((small, 40_000), (big, 100_000)):
            with open(path, "w") as f:
                f.write("x" * size)
        read = lambda path, who="imr:simple", **kw: self.hook("PreToolUse", tool_name="Read", agent_type=who, agent_id="a1", tool_input={"file_path": path, **kw})
        self.assertIn("Grep", read(big)["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(read(big, limit=50))
        self.assertIsNone(read(small))
        self.assertIn("budget", read(small)["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(read(big, who="Explore"))

    def test_fails_open(self):
        config.write_json(config.user_file(), {"levels": "broken"})
        self.assertIsNone(self.hook("UserPromptSubmit", prompt="Correggi il typo nel README"))
        self.assertEqual(len(self.events("error")), 1)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "imr.py"), "hook"], input="not json", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


class Runner(Base):
    def run_task(self, replies, level=1, verify=None, trial=False):
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        with open(os.path.join(bin_dir, "claude"), "w") as f:
            f.write(FAKE)
        os.chmod(f.name, 0o755)
        self.calls = os.path.join(self.dir, "calls")
        os.environ.update(PATH=bin_dir + os.pathsep + os.environ["PATH"], FAKE_LOG=self.calls, FAKE_REPLIES=json.dumps(replies))
        res = runner.run("do it", level, [], self.cfg, self.cwd, verify, say=lambda *_: None, trial=trial)
        with open(self.calls) as f:
            return res, [json.loads(l) for l in f]

    def test_success_first_time(self):
        res, calls = self.run_task({})
        self.assertEqual((res["outcome"], [c["model"] for c in calls], calls[0]["off"]), ("ok", ["haiku"], "1"))

    def test_retry_then_escalate_until_check_passes(self):
        res, calls = self.run_task({"sonnet": {"fixes": True}}, verify="test -f fixed")
        self.assertEqual(res["outcome"], "ok")
        self.assertEqual([(c["model"], c["resume"]) for c in calls], [("haiku", False), ("haiku", True), ("sonnet", False)])
        self.assertIn("[IMR handoff]", calls[2]["prompt"])
        # The fake CLI reports the same session total twice: the resumed attempt adds nothing.
        self.assertAlmostEqual(res["usd"], 0.02)

    def test_trial_goes_straight_to_target(self):
        res, calls = self.run_task({"opus": {"fixes": True}}, 3, "test -f fixed", True)
        self.assertEqual((res["outcome"], [c["model"] for c in calls]), ("ok", ["haiku", "haiku", "opus"]))

    def test_unavailable_model_falls_back(self):
        router.mark("fable", True)
        res, calls = self.run_task({"fable": {"is_error": True, "result": "Fable 5.2 requires usage credits."}}, level=4)
        self.assertEqual((res["outcome"], [c["model"] for c in calls]), ("ok", ["fable", "opus"]))
        self.assertFalse(router.availability()["fable"]["ok"])

    def test_infra_error_does_not_escalate(self):
        res, calls = self.run_task({"haiku": {"is_error": True, "result": "Rate limit exceeded"}})
        self.assertEqual((res["outcome"], len(calls)), ("infra", 1))

    def test_denied_command(self):
        denied = {"haiku": {"result": "STATUS: blocked", "permission_denials": [{"tool_name": "Bash"}]}}
        self.assertEqual(self.run_task(denied)[0]["outcome"], "permission")
        res, calls = self.run_task({**denied, "opus": {"fixes": True}}, 3, "test -f fixed", True)
        self.assertEqual((res["outcome"], calls[-1]["model"]), ("ok", "opus"))

    def test_turn_limit_escalates_and_bounded(self):
        stuck = {"is_error": True, "subtype": "error_max_turns", "result": None}
        res, calls = self.run_task({m: stuck for m in ("haiku", "sonnet", "opus")})
        self.assertEqual((res["outcome"], [c["model"] for c in calls]), ("blocked", ["haiku", "sonnet", "opus"]))


if __name__ == "__main__":
    unittest.main()
