#!/usr/bin/env python3
import contextlib
import io
import json
import os
from pathlib import Path
from unittest import mock

from test_worktree_profile_and_land import HerdBase, run_git


class SpawnHiccups(HerdBase):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.starts = 0
        self.timeout_once = False

        def fake_herdr(*args):
            self.calls.append(args)
            if args[:2] == ("tab", "create"):
                n = sum(c[:2] == ("tab", "create") for c in self.calls)
                return 0, {"result": {"root_pane": {"pane_id": f"p{n}"},
                                      "tab": {"tab_id": f"t{n}"}}}
            if args[:2] == ("worktree", "create"):
                n = sum(c[:2] == ("worktree", "create") for c in self.calls)
                return 0, {"result": {
                    "root_pane": {"pane_id": f"wp{n}",
                                  "cwd": str(self.repo / f"wt{n}")},
                    "tab": {"tab_id": f"wt{n}"},
                    "workspace": {"workspace_id": f"w{n}"},
                }}
            if args[:2] == ("agent", "start"):
                self.starts += 1
                if self.timeout_once and self.starts == 1:
                    return 1, {"raw": "timed out waiting for agent startup"}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: {}),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_args, **_kwargs:
             "muse-spark-1.3-contributor muse-spark-1.2 "
             "muse-wonder-1.0 deepseek-flash"),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def spawn(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_spawn(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def start_call(self):
        return next(c for c in reversed(self.calls) if c[:2] == ("agent", "start"))

    def test_baked_flag_before_kind_is_ignored(self):
        code, out, err = self.spawn(["lane", "--approve", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
        self.assertEqual(self.start_call().count("--approve"), 1)
        self.assertIn("ignoring duplicate pi launch flag --approve", err)

    def test_claude_spawn_level_model_replaces_baked_default(self):
        # P1-4: a spawn-level --model replaces the baked
        # --model claude-fable-5 (replace-not-duplicate, same pattern
        # muse uses) instead of being swallowed as a duplicate flag.
        # See test_pi_spawn_level_model_becomes_route for the pi behavior.
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "Claude Sonnet 4-6 ready"):
            code, out, err = self.spawn(
                ["lane", "--model", "claude-sonnet-4-6", "--kind", "claude"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "claude-sonnet-4-6")
        self.assertNotIn("claude-fable-5", call)
        result = json.loads(out)
        self.assertEqual(result["model"], "claude-sonnet-4-6")
        self.assertTrue(result["model_verified"])
        self.assertEqual(self.read_ledger()["lanes"]["lane"]["model"],
                         "claude-sonnet-4-6")

    def test_claude_spawn_defaults_keep_baked_model_and_effort(self):
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "Claude Fable 5 ready"):
            code, out, err = self.spawn(["lane", "--kind", "claude"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "claude-fable-5")
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "high")
        self.assertTrue(json.loads(out)["model_verified"])

    def test_claude_spawn_effort_override_replaces_baked(self):
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "Claude Fable 5 ready"):
            code, out, err = self.spawn(
                ["lane", "--kind", "claude", "--effort", "medium"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "medium")
        self.assertNotIn("high", call)
        self.assertEqual(self.read_ledger()["lanes"]["lane"]["effort"],
                         "medium")

    def test_claude_reasoning_effort_rejected_with_hint(self):
        code, _, err = self.spawn(
            ["lane", "--kind", "claude", "--reasoning-effort", "low"])
        self.assertEqual(code, 1)
        self.assertIn("claude uses --effort", err)

    def test_codex_spawn_level_model_replaces_baked_dash_m(self):
        # Uniform helper: codex names its model flag -m, so --model
        # replaces the baked -m through the same replace-not-duplicate
        # helper instead of dying unknown-arg.
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "O4 Mini ready"):
            code, out, err = self.spawn(
                ["lane", "--model", "o4-mini", "--kind", "codex"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("-m"), 1)
        self.assertEqual(call[call.index("-m") + 1], "o4-mini")
        self.assertNotIn("--model", call)
        self.assertNotIn("gpt-6-astra", call)
        self.assertEqual(json.loads(out)["model"], "o4-mini")

    def test_muse_spawn_verifies_banner_model(self):
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "muse-spark-1.3-contributor"):
            code, out, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["model_verified"])

    def test_banner_check_false_when_model_absent(self):
        with mock.patch.object(self.herd, "read_pane",
                               return_value="muse-wonder-1.0 ready"):
            self.assertFalse(self.herd.verify_model_banner(
                "lane", "muse-spark-1.3-contributor", deadline_s=1))

    def test_banner_check_none_without_model(self):
        with mock.patch.object(self.herd, "read_pane",
                               side_effect=AssertionError("no pane read")):
            self.assertIsNone(self.herd.verify_model_banner("lane", None))

    def test_banner_check_fails_fast_at_login_gate(self):
        # Live-observed unauthed claude pane: the breadcrumb
        # "Fable 5 with high effort" carries no "claude" token (want is
        # {claude, fable, 5}), parked under the login gate. The advisory
        # check fails on the first read instead of burning the 35s poll.
        reads = []
        banner = ("Fable 5 with high effort \u00b7 API Usage Billing\n"
                  "Not logged in \u00b7 Please run /login")

        def pane(*_a, **_k):
            reads.append(1)
            return banner
        with mock.patch.object(self.herd, "read_pane", pane):
            self.assertFalse(self.herd.verify_model_banner(
                "lane", "claude-fable-5", deadline_s=35))
        self.assertEqual(len(reads), 1)

    def test_pi_spawn_level_model_becomes_route(self):
        # HERD-FLEET: pi bakes no --model, so spawn-level --model routes
        # the lane (verified live against deepseek-flash) instead of
        # erroring as an unknown arg.
        with mock.patch.object(self.herd, "read_pane",
                               lambda *_a, **_k: "DeepSeek Flash"):
            code, out, err = self.spawn(
                ["lane", "--model", "deepseek/deepseek-flash",
                 "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertIn("deepseek/deepseek-flash", call)
        result = json.loads(out)
        self.assertEqual(result["model"], "deepseek/deepseek-flash")
        self.assertTrue(result["model_verified"])

    def test_muse_impl_lane_defaults_to_spark_contributor(self):
        code, out, err = self.spawn(["impl-owner-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "high")
        self.assertNotIn("--contributor-mode", call)
        result = json.loads(out)
        self.assertEqual(result["model"], "muse-spark-1.3-contributor")
        self.assertEqual(self.read_ledger()["lanes"]["impl-owner-a"]["model"],
                         "muse-spark-1.3-contributor")

    def test_muse_fix_lane_also_defaults_to_spark_contributor(self):
        code, out, err = self.spawn(["fix-round-1", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")

    def test_muse_review_lane_defaults_to_spark_contributor(self):
        code, out, err = self.spawn(["review-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")
        self.assertNotIn("--contributor-mode", call)
        self.assertEqual(json.loads(out)["model"],
                         "muse-spark-1.3-contributor")

    def test_muse_non_impl_lane_defaults_to_spark(self):
        code, out, err = self.spawn(["scout-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")

    def test_muse_model_and_effort_overrides_replace_defaults(self):
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--model", "muse-wonder-1.0",
             "--reasoning-effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-wonder-1.0")
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "low")
        self.assertEqual(call[call.index("--contributor-mode") + 1], "on")
        self.assertEqual(json.loads(out)["model"], "muse-wonder-1.0")

    def test_muse_spawn_uses_ledger_default_model(self):
        # Project decision: ledger muse_model replaces the built-in
        # default, with no contributor pin of its own.
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "muse_model": "muse-spark-1.2"})
        code, out, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-spark-1.2")
        self.assertNotIn("--contributor-mode", call)
        self.assertEqual(json.loads(out)["model"], "muse-spark-1.2")

    def test_muse_spawn_explicit_model_wins_over_ledger(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "muse_model": "muse-spark-1.2"})
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--model", "muse-wonder-1.0"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-wonder-1.0")
        self.assertEqual(call[call.index("--contributor-mode") + 1], "on")
        self.assertEqual(json.loads(out)["model"], "muse-wonder-1.0")

    def test_muse_spawn_without_ledger_default_falls_back_to_builtin(self):
        code, out, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         self.herd.MUSE_DEFAULT_MODEL)

    def test_set_muse_model_stores_ledger_default(self):
        self.write_ledger({"ship_mode": "merge",
                           "lanes": {"a": {"state": "queued"}}})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.herd.cmd_set(["muse_model", "muse-spark-1.2"])
        self.assertTrue(json.loads(out.getvalue())["ok"])
        led = self.read_ledger()
        self.assertEqual(led["muse_model"], "muse-spark-1.2")
        self.assertEqual(led["ship_mode"], "merge")
        self.assertEqual(led["lanes"], {"a": {"state": "queued"}})
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                self.herd.cmd_set(["muse_model"])
                missing_code = 0
            except SystemExit as exc:
                missing_code = exc.code
        self.assertEqual(missing_code, 1)

    def test_truly_unknown_flag_still_fails(self):
        code, out, err = self.spawn(["lane", "--kind", "pi", "--bogus"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(json.loads(err)["error"], "unknown arg --bogus")

    def test_spawn_timeout_flag_rides_agent_start(self):
        code, out, err = self.spawn(["lane", "--kind", "pi",
                                     "--timeout", "60000"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--timeout") + 1], "60000")

    def test_spawn_reports_startup_ms(self):
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        ms = json.loads(out)["startup_ms"]
        self.assertIsInstance(ms, int)
        self.assertGreaterEqual(ms, 0)

    def test_spawn_invalid_timeout_dies_before_tab_create(self):
        code, _, err = self.spawn(["lane", "--kind", "pi",
                                   "--timeout", "soon"])
        self.assertEqual(code, 1)
        self.assertIn("invalid agent-start timeout", err)
        self.assertFalse(any(c[:2] == ("tab", "create")
                             for c in self.calls))

    def test_timeout_env_override_and_clamp(self):
        with mock.patch.dict(os.environ,
                             {"HERD_AGENT_START_TIMEOUT_MS": "45000"}):
            code, _, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.start_call()[
            self.start_call().index("--timeout") + 1], "45000")
        with mock.patch.dict(os.environ,
                             {"HERD_AGENT_START_TIMEOUT_MS": "9999999"}):
            code, _, err = self.spawn(["lane2", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.start_call()[
            self.start_call().index("--timeout") + 1], "300000")
        self.assertIn("clamped", err)

    def test_timeout_table_within_herdr_max(self):
        for kind, ms in self.herd.AGENT_START_TIMEOUT_KIND_MS.items():
            self.assertLessEqual(ms, self.herd.AGENT_START_TIMEOUT_MAX_MS)
        self.assertEqual(self.herd.agent_start_timeout("muse", None),
                         "180000")

    def test_overlong_lane_name_dies_before_tab_create(self):
        code, _, err = self.spawn(["x" * 33, "--kind", "pi"])
        self.assertEqual(code, 1)
        self.assertIn("invalid lane name", err)
        self.assertFalse(any(c[:2] == ("tab", "create")
                             for c in self.calls))

    def test_startup_timeout_cleans_up_and_retries_once(self):
        self.timeout_once = True
        code, out, err = self.spawn(["lane", "--kind", "pi", "--worktree"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result["pane"], "wp2")
        self.assertEqual(self.starts, 2)
        self.assertEqual(sum(c[:2] == ("worktree", "create") for c in self.calls), 2)
        self.assertEqual(sum(c[:2] == ("worktree", "remove") for c in self.calls), 1)
        self.assertIn("retrying once", err)

    def test_plain_tab_startup_timeout_retries(self):
        self.timeout_once = True
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["pane"], "p2")
        self.assertEqual(self.starts, 2)
        self.assertEqual(sum(c[:2] == ("tab", "close") for c in self.calls), 1)

    def test_profile_worktree_timeout_removes_worktree_and_reuses_branch(self):
        (Path.home() / ".pi" / "agent-test").mkdir(parents=True)
        self.timeout_once = True
        code, out, err = self.spawn(
            ["lane", "--kind", "pi", "--worktree", "--profile", "test"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["pane"], "p2")
        self.assertEqual(self.starts, 2)
        self.assertEqual(sum(c[:2] == ("tab", "close") for c in self.calls), 1)
        wt = Path(self.herd.WORKTREES) / "proj-lane"
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.read_ledger()["lanes"]["lane"]["cwd"], str(wt))


class SpawnReclaim(HerdBase):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.tabs = []
        self.panes = []

        def fake_herdr(*args):
            self.calls.append(args)
            if args[:2] == ("tab", "create"):
                n = sum(c[:2] == ("tab", "create") for c in self.calls)
                return 0, {"result": {"root_pane": {"pane_id": f"p{n}"},
                                      "tab": {"tab_id": f"t{n}"}}}
            if args[:2] == ("tab", "list"):
                return 0, {"result": {"tabs": list(self.tabs)}}
            if args[:2] == ("pane", "list"):
                return 0, {"result": {"panes": list(self.panes)}}
            if args[:2] == ("agent", "start"):
                return 0, {}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: {}),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_args, **_kwargs:
             "muse-spark-1.3-contributor muse-spark-1.2 "
             "muse-wonder-1.0 deepseek-flash"),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def spawn(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_spawn(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def start_call(self):
        return next(c for c in reversed(self.calls) if c[:2] == ("agent", "start"))

    def write_lane(self, **fields):
        rec = {"kind": "pi", "pane": "p9", "tab": "t9",
               "cwd": str(self.repo), "state": "queued", "ours": True}
        rec.update(fields)
        self.write_ledger({"ship_mode": "scratch", "lanes": {"lane": rec}})

    def expose_tab(self, cwd=None):
        self.tabs = [{"tab_id": "t9", "label": "lane", "number": 3}]
        self.panes = [{"pane_id": "p9", "tab_id": "t9",
                       "cwd": cwd if cwd is not None else str(self.repo)}]

    def test_reclaim_reuses_recorded_model_and_extras(self):
        self.write_lane(model="deepseek/deepseek-flash",
                        extra=["--verbose"])
        self.expose_tab()
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result.get("reclaimed"))
        self.assertEqual((result["pane"], result["tab"]), ("p9", "t9"))
        call = self.start_call()
        self.assertIn("deepseek/deepseek-flash", call)
        self.assertIn("--verbose", call)
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))
        rec = self.read_ledger()["lanes"]["lane"]
        self.assertEqual(rec["model"], "deepseek/deepseek-flash")
        self.assertEqual(rec["extra"], ["--verbose"])

    def test_current_argv_overrides_record(self):
        self.write_lane(model="deepseek/deepseek-flash",
                        extra=["--verbose"])
        self.expose_tab()
        code, out, err = self.spawn(
            ["lane", "--kind", "pi", "--model", "other/other-model",
             "--", "--quiet"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result.get("reclaimed"))
        call = self.start_call()
        self.assertIn("other/other-model", call)
        self.assertIn("--quiet", call)
        self.assertNotIn("deepseek/deepseek-flash", call)
        self.assertNotIn("--verbose", call)
        rec = self.read_ledger()["lanes"]["lane"]
        self.assertEqual(rec["model"], "other/other-model")
        self.assertEqual(rec["extra"], ["--quiet"])

    def test_explicit_model_keeps_recorded_extras_without_ddash(self):
        self.write_lane(model="deepseek/deepseek-flash",
                        extra=["--verbose"])
        self.expose_tab()
        code, out, err = self.spawn(
            ["lane", "--kind", "pi", "--model", "other/other-model"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertIn("other/other-model", call)
        self.assertIn("--verbose", call)

    def test_reclaim_muse_effort_override_reuses_recorded_model(self):
        self.write_lane(kind="muse", model="muse-spark-1.3-contributor",
                        effort="low", extra=[])
        self.expose_tab()
        code, out, err = self.spawn(
            ["lane", "--kind", "muse", "--reasoning-effort", "high"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "high")
        self.assertIn("muse-spark-1.3-contributor", call)
        rec = self.read_ledger()["lanes"]["lane"]
        self.assertEqual(rec["effort"], "high")

    def test_no_live_agent_no_recorded_tab_creates_fresh(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "lane": {"kind": "pi", "state": "queued"}}})
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertFalse(result.get("reclaimed", False))
        self.assertEqual((result["pane"], result["tab"]), ("p1", "t1"))
        self.assertTrue(any(c[:2] == ("tab", "create") for c in self.calls))
        rec = self.read_ledger()["lanes"]["lane"]
        self.assertEqual(rec["extra"], [])

    def test_reclaim_kind_mismatch_dies(self):
        self.write_lane(model="deepseek/deepseek-flash", extra=[])
        self.expose_tab()
        code, out, err = self.spawn(["lane", "--kind", "muse"])
        self.assertEqual(code, 1)
        self.assertIn("recorded as kind pi", err)
        self.assertFalse(any(c[:2] == ("agent", "start") for c in self.calls))
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_reclaim_foreign_cwd_dies(self):
        self.write_lane(model="deepseek/deepseek-flash", extra=[])
        self.expose_tab(cwd="/tmp/elsewhere")
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 1)
        self.assertIn("does not match this project", err)
        self.assertFalse(any(c[:2] == ("agent", "start") for c in self.calls))
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))


class LandDirtyPaths(HerdBase):
    def land(self, lane):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_land([lane])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def make_lane_branch(self, lane):
        branch = f"lane/{lane}"
        run_git(self.repo, "checkout", "-b", branch)
        (self.repo / "lane.txt").write_text("lane\n")
        run_git(self.repo, "add", "lane.txt")
        run_git(self.repo, "commit", "-m", "lane")
        run_git(self.repo, "checkout", "main")
        return branch

    def test_project_dirty_error_lists_untracked_and_modified_paths(self):
        branch = self.make_lane_branch("project-dirty")
        self.write_ledger({"ship_mode": "merge", "lanes": {
            "project-dirty": {"kind": "pi", "state": "reviewed",
                              "branch": branch, "base": "main"}}})
        (self.repo / "seed.txt").write_text("modified\n")
        (self.repo / "new.txt").write_text("untracked\n")

        code, out, err = self.land("project-dirty")

        self.assertEqual((code, out), (4, ""))
        detail = json.loads(err)
        self.assertEqual(detail["modified"], ["seed.txt"])
        self.assertEqual(detail["untracked"], ["new.txt"])

    def test_lane_dirty_error_lists_untracked_and_modified_paths(self):
        branch = self.make_lane_branch("lane-dirty")
        worktree = Path(self.tmp.name) / "lane-worktree"
        run_git(self.repo, "worktree", "add", str(worktree), branch)
        (worktree / "seed.txt").write_text("modified\n")
        (worktree / "new.txt").write_text("untracked\n")
        self.write_ledger({"ship_mode": "merge", "lanes": {
            "lane-dirty": {"kind": "pi", "state": "reviewed",
                           "branch": branch, "base": "main",
                           "cwd": str(worktree)}}})

        code, out, err = self.land("lane-dirty")

        self.assertEqual((code, out), (4, ""))
        detail = json.loads(err)
        self.assertEqual(detail["modified"], ["seed.txt"])
        self.assertEqual(detail["untracked"], ["new.txt"])
        self.assertIn("lane lane-dirty worktree", detail["error"])
