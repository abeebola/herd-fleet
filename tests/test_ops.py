#!/usr/bin/env python3
"""herd ops: start (or adopt) the orchestrator pane with the doctrine
preloaded. Lanes get briefs; ops is the one pane that force-loads the
skill at startup (muse: first prompt; pi: --skill)."""
import contextlib
import io
import json
import os
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class OpsTests(HerdBase):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.agents = {}

        def fake_herdr(*args):
            self.calls.append(args)
            if args[:2] == ("tab", "create"):
                n = sum(c[:2] == ("tab", "create") for c in self.calls)
                return 0, {"result": {"root_pane": {"pane_id": f"p{n}"},
                                      "tab": {"tab_id": f"t{n}"}}}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: self.agents),
            ("pretrust", lambda *_: None),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def ops(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_ops(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def start_call(self):
        return next(c for c in reversed(self.calls) if c[:2] == ("agent", "start"))

    def tab_call(self):
        return next(c for c in reversed(self.calls) if c[:2] == ("tab", "create"))

    def test_ops_defaults_to_muse_with_preload_prompt(self):
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertIn("muse", call)
        self.assertEqual(call[2], "ops")
        # Orchestrator default: wonder on the contributor tier (contributor
        # mode is passed explicitly, not left to the saved setting), high.
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-wonder-1.0")
        self.assertEqual(call.count("--contributor-mode"), 1)
        self.assertEqual(call[call.index("--contributor-mode") + 1], "on")
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "high")
        prompt = call[-1]
        self.assertIn("herdr-fleet skill", prompt)
        self.assertIn("preflight", prompt)
        self.assertIn("ops", self.tab_call())  # tab labeled ops

    def test_ops_muse_model_and_effort_overrides_replace_defaults(self):
        code, out, err = self.ops(
            ["--model", "muse-spark-1.2", "--reasoning-effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-spark-1.2")
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "low")
        # An explicit model override replaces the whole default route.
        self.assertNotIn("--contributor-mode", call)

    def test_ops_model_after_kind_pi_still_routes(self):
        code, out, err = self.ops(
            ["--model", "deepseek/deepseek-flash", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertIn("deepseek/deepseek-flash", self.start_call())

    def test_ops_pi_gets_skill_dir_and_model(self):
        code, out, err = self.ops(
            ["--kind", "pi", "--model", "deepseek/deepseek-flash"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertIn("--skill", call)
        skill = call[call.index("--skill") + 1]
        self.assertTrue(os.path.isfile(os.path.join(skill, "SKILL.md")))
        self.assertIn("deepseek/deepseek-flash", call)

    def test_ops_adopts_live_ops(self):
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p9", "tab_id": "w1:t9"}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["adopted"])
        self.assertEqual(result["pane"], "w1:p9")
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_ops_refuses_other_kind(self):
        self.agents["ops"] = {"name": "ops", "agent": "pi",
                              "pane_id": "w1:p9", "tab_id": "w1:t9"}
        code, out, err = self.ops([])
        self.assertEqual(code, 1)
        self.assertIn("runs kind pi", err)

    def test_ops_unknown_arg_fails(self):
        code, out, err = self.ops(["--bogus"])
        self.assertEqual(code, 1)
        self.assertIn("unknown arg --bogus", err)

    def test_ops_model_rejected_for_claude(self):
        code, out, err = self.ops(["--kind", "claude", "--model", "x"])
        self.assertEqual(code, 1)
        self.assertIn("--model is only supported for --kind muse|pi", err)

    def test_ops_missing_skill_dir_fails(self):
        with mock.patch.object(self.herd, "ops_skill_dir", lambda: None):
            code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 1)
        self.assertIn("not found next to herd", err)

    def test_ops_writes_no_ledger(self):
        self.ops([])
        self.assertFalse(os.path.exists(
            os.path.join(str(self.repo), ".herd", "ledger.json")))


if __name__ == "__main__":
    import unittest
    unittest.main()
