#!/usr/bin/env python3
"""herd ops: start (or adopt) the orchestrator pane with the doctrine
preloaded. Lanes get briefs; ops is the one pane that force-loads the
skill at startup (muse: first prompt; pi: --skill)."""
import contextlib
import io
import json
import os
import re
import types
from unittest import mock

from test_worktree_profile_and_land import HerdBase


# Pane text covering every default/override model the suite starts, so the
# advisory banner check resolves on the first poll instead of timing out.
_VERIFY_BANNER = ("muse-spark-1.3-contributor muse-spark-1.2 "
                  "muse-wonder-1.0 deepseek-flash")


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
            ("read_pane", lambda *_a, **_k: _VERIFY_BANNER),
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
        # Per-project identity: the agent is named for this project, not
        # the global "ops" (two same-basename projects must not collide).
        self.assertEqual(call[2], self.herd.ops_agent_name())
        # Orchestrator default: spark contributor, xhigh effort. An explicit
        # Wonder route pins contributor mode; the Spark default needs no flag.
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")
        self.assertNotIn("--contributor-mode", call)
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "xhigh")
        prompt = call[-1]
        self.assertIn("herdr-fleet skill", prompt)
        self.assertIn("preflight", prompt)
        # The tab carries the scoped name so projects stay recognizable.
        self.assertIn(self.herd.ops_agent_name(), self.tab_call())

    def test_ops_reports_model_verified(self):
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["model_verified"])

    def test_ops_reports_startup_ms(self):
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        ms = json.loads(out)["startup_ms"]
        self.assertIsInstance(ms, int)
        self.assertGreaterEqual(ms, 0)

    def test_ops_timeout_flag_rides_agent_start(self):
        code, out, err = self.ops(["--timeout", "60000"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--timeout") + 1], "60000")

    def test_name_without_session_hints_at_session_scope(self):
        code, out, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["name"], "custom")
        self.assertIn("--name sets the agent identity only", err)
        self.assertIn("--session custom", err)

    def test_name_hint_absent_without_name_or_with_session(self):
        code, _, err = self.ops([])
        self.assertEqual(code, 0, err)
        self.assertNotIn("agent identity only", err)
        code, _, err = self.ops(["--name", "custom",
                                 "--session", "blue"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("agent identity only", err)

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

    def test_ops_uses_ledger_default_model(self):
        # Project decision: ledger muse_model replaces the built-in
        # default, with no contributor pin of its own.
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "muse_model": "muse-spark-1.2"})
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-spark-1.2")
        self.assertNotIn("--contributor-mode", call)

    def test_ops_explicit_model_wins_over_ledger(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "muse_model": "muse-spark-1.2"})
        code, out, err = self.ops(["--model", "muse-wonder-1.0"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], "muse-wonder-1.0")
        self.assertEqual(call[call.index("--contributor-mode") + 1], "on")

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
        # Legacy compat: adopted because the pane cwd matches this project.
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p9", "tab_id": "w1:t9",
                              "cwd": str(self.repo)}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["adopted"])
        self.assertEqual(result["pane"], "w1:p9")
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_ops_refuses_other_kind(self):
        self.agents["ops"] = {"name": "ops", "agent": "pi",
                              "pane_id": "w1:p9", "tab_id": "w1:t9",
                              "cwd": str(self.repo)}
        code, out, err = self.ops([])
        self.assertEqual(code, 1)
        self.assertIn("runs kind pi", err)

    def test_ops_unknown_arg_fails(self):
        code, out, err = self.ops(["--bogus"])
        self.assertEqual(code, 1)
        self.assertIn("unknown arg --bogus", err)

    def test_ops_claude_dies_with_doctrine_message(self):
        # P1-5: no silent skill-less pane. --model parses for claude
        # (no "--model is only supported" gate), then the start refuses
        # with the doctrine reason and the kinds that carry it.
        code, out, err = self.ops(["--kind", "claude", "--model", "x"])
        self.assertEqual(code, 1)
        self.assertIn("no doctrine path for --kind claude", err)
        self.assertIn("--kind muse|pi", err)
        self.assertNotIn("only supported for", err)
        self.assertFalse(any(c[:2] == ("agent", "start") for c in self.calls))

    def test_ops_claude_doctrine_die_regardless_of_arg_order(self):
        # Pre-scan already resolves --kind, so a leading --model still
        # routes to claude (and then to the doctrine refusal, not a
        # muse|pi gate error).
        code, out, err = self.ops(["--model", "x", "--kind", "claude"])
        self.assertEqual(code, 1)
        self.assertIn("no doctrine path for --kind claude", err)

    def test_ops_claude_effort_parses_then_doctrine_dies(self):
        code, out, err = self.ops(["--kind", "claude", "--effort", "medium"])
        self.assertEqual(code, 1)
        self.assertIn("no doctrine path for --kind claude", err)

    def test_ops_claude_reasoning_effort_rejected_with_hint(self):
        code, out, err = self.ops(
            ["--kind", "claude", "--reasoning-effort", "low"])
        self.assertEqual(code, 1)
        self.assertIn("claude uses --effort", err)

    def test_ops_effort_error_names_user_flag(self):
        code, out, err = self.ops(["--kind", "pi", "--effort", "low"])
        self.assertEqual(code, 1)
        self.assertIn("--effort is only supported", err)
        self.assertNotIn("--reasoning-effort is only supported", err)

    def test_ops_codex_dies_with_doctrine_message(self):
        code, out, err = self.ops(["--kind", "codex"])
        self.assertEqual(code, 1)
        self.assertIn("no doctrine path for --kind codex", err)
        self.assertFalse(any(c[:2] == ("agent", "start") for c in self.calls))

    def test_ops_missing_skill_dir_fails(self):
        with mock.patch.object(self.herd, "ops_skill_dir", lambda: None):
            code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 1)
        self.assertIn("not found next to herd", err)

    def test_ops_writes_no_ledger(self):
        self.ops([])
        self.assertFalse(os.path.exists(
            os.path.join(str(self.repo), ".herd", "ledger.json")))


class OpsScopingTests(HerdBase):
    """One TUI, many projects: the orchestrator agent is named per
    project, so `herd ops` from another directory never adopts this
    project's live orchestrator (and vice versa)."""

    def setUp(self):
        super().setUp()
        self.calls = []
        self.agents = {}
        self.tabs = []
        self.panes = []

        def fake_herdr(*args):
            self.calls.append(args)
            if args[:2] == ("tab", "create"):
                n = sum(c[:2] == ("tab", "create") for c in self.calls)
                return 0, {"result": {"root_pane": {"pane_id": f"p{n}"},
                                      "tab": {"tab_id": f"t{n}"}}}
            if args[:2] == ("tab", "list"):
                return 0, {"result": {"tabs": self.tabs}}
            if args[:2] == ("pane", "list"):
                return 0, {"result": {"panes": self.panes}}
            if args[:2] == ("agent", "start"):
                return 0, {}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: self.agents),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_a, **_k: _VERIFY_BANNER),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def scoped(self):
        return self.herd.ops_agent_name()

    def ops(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_ops(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_scoped_agent_adopted_for_own_project(self):
        self.agents[self.scoped()] = {
            "name": self.scoped(), "agent": "muse",
            "pane_id": "w1:p9", "tab_id": "w1:t9",
            "cwd": str(self.repo)}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["adopted"])
        self.assertEqual(result["name"], self.scoped())
        self.assertEqual(result["pane"], "w1:p9")
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_other_projects_ops_not_adopted(self):
        # Another project's legacy `ops` (cwd elsewhere) and a foreign
        # scoped name are both ignored: this project starts its own.
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p1", "tab_id": "w1:t1",
                              "cwd": "/elsewhere"}
        self.agents["ops-other-abcdef"] = {
            "name": "ops-other-abcdef", "agent": "muse",
            "pane_id": "w1:p2", "tab_id": "w1:t2", "cwd": "/elsewhere"}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertNotIn("adopted", result)
        self.assertEqual(result["name"], self.scoped())
        self.assertTrue(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_legacy_ops_adopted_by_matching_cwd(self):
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p9", "tab_id": "w1:t9",
                              "cwd": str(self.repo)}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["adopted"])
        self.assertEqual(result["name"], "ops")
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_scoped_names_do_not_collide_on_basename(self):
        other = os.path.join(os.path.dirname(str(self.repo)), "shadow",
                             os.path.basename(str(self.repo)))
        with mock.patch.object(self.herd, "PROJECT", other):
            foreign = self.herd.ops_agent_name()
        mine = self.scoped()
        self.assertNotEqual(mine, foreign)
        base = os.path.basename(str(self.repo)).lower()
        self.assertTrue(mine.startswith(f"ops-{base}-"))
        self.assertTrue(foreign.startswith(f"ops-{base}-"))

    def test_scoped_kind_mismatch_dies(self):
        self.agents[self.scoped()] = {
            "name": self.scoped(), "agent": "pi",
            "pane_id": "w1:p9", "tab_id": "w1:t9",
            "cwd": str(self.repo)}
        code, out, err = self.ops([])
        self.assertEqual(code, 1)
        self.assertIn("runs kind pi", err)

    def test_name_override_adopt_and_start(self):
        self.agents["custom"] = {"name": "custom", "agent": "muse",
                                 "pane_id": "w1:p9", "tab_id": "w1:t9",
                                 "cwd": str(self.repo)}
        code, out, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["adopted"])
        self.agents.clear()
        self.calls.clear()
        code, out, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        start = next(c for c in reversed(self.calls)
                     if c[:2] == ("agent", "start"))
        self.assertEqual(start[2], "custom")

    def test_dead_ops_tab_of_other_project_not_reclaimed(self):
        self.tabs = [{"tab_id": "w1:t4", "label": "ops", "number": 4}]
        self.panes = [{"pane_id": "w1:p4", "tab_id": "w1:t4",
                       "cwd": "/elsewhere"}]
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        self.assertNotIn("reclaimed", out)
        self.assertTrue(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_dead_scoped_tab_reclaimed(self):
        self.tabs = [{"tab_id": "w1:t4", "label": self.scoped(), "number": 4}]
        self.panes = [{"pane_id": "w1:p4", "tab_id": "w1:t4",
                       "cwd": str(self.repo)}]
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["reclaimed"])
        self.assertEqual(result["name"], self.scoped())
        self.assertEqual((result["tab"], result["pane"]), ("w1:t4", "w1:p4"))
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_session_flag_requires_value(self):
        code, out, err = self.ops(["--session"])
        self.assertEqual(code, 1)
        self.assertIn("--session requires a value", err)

    def test_scoped_name_shape(self):
        # Concrete shape, not a self-reference: ops-<slug>-<48-bit hex>,
        # the whole name within herdr's 1-32 char agent-name limit.
        self.assertRegex(self.scoped(), r"^ops-[a-z0-9-]{1,15}-[0-9a-f]{12}$")
        self.assertNotRegex(self.scoped(), r"--[0-9a-f]{12}$")

    def test_slug_truncation_strips_trailing_dash(self):
        # A cut right after a separator must not leave a double dash.
        other = os.path.join(os.path.dirname(str(self.repo)),
                             "x" * 14 + "-tail")
        with mock.patch.object(self.herd, "PROJECT", other):
            name = self.herd.ops_agent_name()
        self.assertRegex(name, r"^ops-x{14}-[0-9a-f]{12}$")

    def test_slug_truncated_to_bounded_length(self):
        long_base = "a" * 200
        other = os.path.join(os.path.dirname(str(self.repo)), long_base)
        with mock.patch.object(self.herd, "PROJECT", other):
            name = self.herd.ops_agent_name()
        slug = name[len("ops-"):-len("-") - 12]
        self.assertLessEqual(len(slug), 15)
        self.assertRegex(name, r"^ops-[a-z0-9-]{1,15}-[0-9a-f]{12}$")

    def test_scoped_name_fits_herdr_agent_limit(self):
        # Regression: a long project basename (e.g. sa-einvoice-frontend)
        # produced a 37-char scoped name herdr rejects with
        # invalid_agent_name. The full name must match herdr's rule.
        other = os.path.join(os.path.dirname(str(self.repo)),
                             "sa-einvoice-frontend")
        with mock.patch.object(self.herd, "PROJECT", other):
            name = self.herd.ops_agent_name()
        self.assertRegex(name, r"^[a-z][a-z0-9-_]{0,31}$")

    def test_invalid_name_override_dies_before_start(self):
        code, _, err = self.ops(["--name", "Bad_name!"])
        self.assertEqual(code, 1)
        self.assertIn("invalid", err)
        self.assertFalse(any(c[:2] == ("agent", "start")
                             for c in self.calls))

    def test_legacy_ops_missing_cwd_not_adopted(self):
        # Fail closed: no cwd means unknown provenance — start this
        # project's own orchestrator instead of adopting.
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p1", "tab_id": "w1:t1"}
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        self.assertNotIn("adopted", json.loads(out))
        self.assertTrue(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_scoped_agent_foreign_cwd_dies_up_front(self):
        # The scoped name is live but foreign: no adopt, and no
        # doomed duplicate-name start either (no tab churned).
        self.agents[self.scoped()] = {
            "name": self.scoped(), "agent": "muse",
            "pane_id": "w1:p9", "tab_id": "w1:t9",
            "cwd": "/elsewhere"}
        code, out, err = self.ops([])
        self.assertEqual(code, 1)
        self.assertIn("does not match this project", err)
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_dead_legacy_matching_cwd_reclaimed(self):
        self.tabs = [{"tab_id": "w1:t4", "label": "ops", "number": 4}]
        self.panes = [{"pane_id": "w1:p4", "tab_id": "w1:t4",
                       "cwd": str(self.repo)}]
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["reclaimed"])
        self.assertEqual((result["tab"], result["pane"]), ("w1:t4", "w1:p4"))
        self.assertFalse(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_dead_legacy_missing_cwd_not_reclaimed(self):
        self.tabs = [{"tab_id": "w1:t4", "label": "ops", "number": 4}]
        self.panes = [{"pane_id": "w1:p4", "tab_id": "w1:t4"}]
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        self.assertNotIn("reclaimed", out)
        self.assertTrue(any(c[:2] == ("tab", "create") for c in self.calls))

    def test_dead_scoped_skips_paneless_newest(self):
        self.tabs = [{"tab_id": "w1:t4", "label": self.scoped(), "number": 4},
                     {"tab_id": "w1:t2", "label": self.scoped(), "number": 2}]
        self.panes = [{"pane_id": "w1:p2", "tab_id": "w1:t2",
                       "cwd": str(self.repo)}]
        code, out, err = self.ops([])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["reclaimed"])
        self.assertEqual((result["tab"], result["pane"]), ("w1:t2", "w1:p2"))


class OpsSessionRoutingTests(HerdBase):
    """`--session`/`HERD_SESSION` scope `ops` to a named session at the
    CLI's own `--session` flag (verified against the real binary); other
    verbs never consult the env and keep riding HERDR_SOCKET_PATH."""

    def setUp(self):
        super().setUp()
        self.argv_seen = []
        self.attached = []
        # Routing tests control HERD_SESSION explicitly; never inherit it.
        sentinel = object()
        saved = os.environ.pop("HERD_SESSION", sentinel)
        if saved is not sentinel:
            self.addCleanup(os.environ.__setitem__, "HERD_SESSION", saved)
        for name, replacement in [
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_a, **_k: _VERIFY_BANNER),
            ("attach_tui", lambda tab: self.attached.append(tab)),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        run_patch = mock.patch.object(self.herd, "subprocess")
        self.sub = run_patch.start()
        self.addCleanup(run_patch.stop)

        def fake_run(argv, **kwargs):
            self.argv_seen.append(list(argv))
            sub = list(argv[1:])
            if sub[:1] == ["--session"]:
                sub = sub[2:]  # strip the routed session prefix
            if sub[:2] == ["agent", "list"]:
                payload = {"result": {"agents": []}}
            elif sub[:2] == ["tab", "list"]:
                payload = {"result": {"tabs": []}}
            elif sub[:2] == ["pane", "list"]:
                payload = {"result": {"panes": []}}
            elif sub[:2] == ["tab", "create"]:
                payload = {"result": {"root_pane": {"pane_id": "p9"},
                                      "tab": {"tab_id": "t9"}}}
            else:
                payload = {}
            return types.SimpleNamespace(returncode=0,
                                         stdout=json.dumps(payload),
                                         stderr="")
        self.sub.run.side_effect = fake_run

    def ops(self, argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        env = env or {}
        with mock.patch.dict(os.environ, env, clear=False):
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                try:
                    self.herd.cmd_ops(argv)
                except SystemExit as exc:
                    code = exc.code
        return code, out.getvalue(), err.getvalue()

    def daemon_argvs(self):
        # Every real herdr invocation (ps probes use the same runner but
        # none run here: attach is stubbed).
        return [a for a in self.argv_seen if a[:1] == ["herdr"]]

    def test_session_flag_prefixes_every_herdr_call(self):
        code, out, err = self.ops(["--session", "blue"])
        self.assertEqual(code, 0, err)
        self.assertTrue(self.daemon_argvs())
        for argv in self.daemon_argvs():
            self.assertEqual(argv[:3], ["herdr", "--session", "blue"])
        self.assertEqual(self.attached, ["t9"])
        self.assertEqual(json.loads(out)["name"],
                         self.herd.ops_agent_name())

    def test_session_env_prefixes_when_no_flag(self):
        code, out, err = self.ops([], env={"HERD_SESSION": "green"})
        self.assertEqual(code, 0, err)
        self.assertTrue(self.daemon_argvs())
        for argv in self.daemon_argvs():
            self.assertEqual(argv[:3], ["herdr", "--session", "green"])

    def test_flag_wins_over_session_env(self):
        code, out, err = self.ops(["--session", "red"],
                                  env={"HERD_SESSION": "green"})
        self.assertEqual(code, 0, err)
        for argv in self.daemon_argvs():
            self.assertEqual(argv[:3], ["herdr", "--session", "red"])

    def test_no_session_leaves_invocation_unchanged(self):
        self.herd.herdr("agent", "list")
        self.assertEqual(self.argv_seen[-1], ["herdr", "agent", "list"])

    def test_session_env_ignored_outside_ops(self):
        # HERD_SESSION scopes `ops` only: any other verb's invocation —
        # even with the var exported inside another session's pane —
        # rides HERDR_SOCKET_PATH untouched.
        with mock.patch.dict(os.environ, {"HERD_SESSION": "blue"}):
            self.herd.herdr("agent", "list")
        self.assertEqual(self.argv_seen[-1], ["herdr", "agent", "list"])

    def test_named_session_boots_its_server(self):
        # Run the real _boot_server (fresh module: the base fixture
        # guards it with a raising stub) with Popen stubbed, so a
        # regression to a plain `herdr server` Popen fails here.
        from test_pretrust import load_herd
        real = load_herd()
        real.CLI_SESSION = "blue"
        with mock.patch.object(real, "subprocess") as sub:
            real._boot_server()
        sub.Popen.assert_called_once()
        self.assertEqual(sub.Popen.call_args[0][0],
                         ["herdr", "--session", "blue", "server"])
        real.CLI_SESSION = None
        with mock.patch.object(real, "subprocess") as sub:
            real._boot_server()
        self.assertEqual(sub.Popen.call_args[0][0], ["herdr", "server"])


class OpsRestartRecoveryTests(HerdBase):
    """Post-restart reclaim must reuse the original launch flags, not
    silently downgrade to defaults (issue #6)."""

    def setUp(self):
        super().setUp()
        sentinel = object()
        saved = os.environ.pop("HERD_SESSION", sentinel)
        if saved is not sentinel:
            self.addCleanup(os.environ.__setitem__, "HERD_SESSION", saved)
        self.tabs = []
        self.panes = []
        self.agents = {}
        self.starts = []
        self.tab_count = 0
        self.real_live_agents = self.herd.live_agents

        def fake_herdr(*args):
            if args[:2] == ("agent", "list"):
                return 0, {"result": {
                    "agents": list(self.agents.values())}}
            if args[:2] == ("tab", "list"):
                return 0, {"result": {"tabs": self.tabs}}
            if args[:2] == ("pane", "list"):
                return 0, {"result": {"panes": self.panes}}
            if args[:2] == ("tab", "create"):
                self.tab_count += 1
                label = args[args.index("--label") + 1]
                tab = f"t{self.tab_count}"
                pane = f"p{self.tab_count}"
                self.tabs.append({"tab_id": tab, "label": label,
                                  "number": self.tab_count})
                self.panes.append({"pane_id": pane, "tab_id": tab,
                                   "cwd": self.herd.PROJECT})
                return 0, {"result": {"root_pane": {"pane_id": pane},
                                      "tab": {"tab_id": tab}}}
            if args[:2] == ("agent", "start"):
                self.starts.append(args)
                return 0, {}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: {
                a.get("name"): a for a in self.agents.values()}),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_a, **_k: _VERIFY_BANNER),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def ops(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_ops(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def restart(self):
        """Simulate a machine restart: agent processes die, tab layout
        persists."""
        self.agents = {}

    def start_call(self):
        return self.starts[-1]

    def test_reclaim_reuses_recorded_model_effort_and_extras(self):
        code, out, err = self.ops(
            ["--name", "custom", "--model", "muse-wonder-1.0",
             "--reasoning-effort", "low", "--", "--my-flag", "v"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-wonder-1.0")
        self.restart()
        code, out, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-wonder-1.0")
        self.assertEqual(call[call.index("--reasoning-effort") + 1],
                         "low")
        self.assertEqual(call[call.index("--contributor-mode") + 1],
                         "on")
        self.assertIn("--my-flag", call)
        self.assertEqual(call[call.index("--my-flag") + 1], "v")

    def test_current_argv_overrides_recorded_config(self):
        code, _, err = self.ops(
            ["--name", "custom", "--model", "muse-wonder-1.0"])
        self.assertEqual(code, 0, err)
        self.restart()
        code, _, err = self.ops(
            ["--name", "custom", "--model", "muse-spark-1.3-contributor",
             "--", "--fresh", "1"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1],
                         "muse-spark-1.3-contributor")
        self.assertNotIn("--contributor-mode", call)
        self.assertIn("--fresh", call)

    def test_legacy_bare_high_replays_as_explicit(self):
        # Pre-change defaults were recorded as null, so a legacy bare
        # "high" with no explicit marker can only be an explicit
        # `--reasoning-effort high` choice: it still replays. (An earlier
        # revision of this test asserted the opposite — that bare high is
        # an old implicit default upgrading to xhigh — but that invariant
        # is unproducible by the pre-change recorder, which wrote None on
        # default launches. Owner call: the mistaken-premise version is
        # replaced, not kept as a migration, because no real legacy record
        # can hold an implicit high.)
        self.herd.save_ops_memory("custom", {
            "kind": "muse", "model": None, "effort": "high", "extra": []})
        self.restart()
        code, _, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1],
                         "high")

    def test_explicit_high_memory_still_replays(self):
        # An explicitly chosen high, once recorded with its marker, is
        # still replayed (legacy bare high above is what is ignored).
        self.herd.save_ops_memory("custom", {
            "kind": "muse", "model": None, "effort": "high",
            "effort_explicit": True, "extra": []})
        self.restart()
        code, _, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1],
                         "high")

    def test_implicit_launch_remembers_implicit(self):
        # A launch with no explicit flag stays on the new default across
        # a restart instead of pinning any remembered implicit tier.
        code, _, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--reasoning-effort") + 1],
                         "xhigh")
        self.restart()
        code, _, err = self.ops(["--name", "custom"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(call[call.index("--reasoning-effort") + 1],
                         "xhigh")

    def test_live_agents_ignores_kindless_stale_records(self):
        self.agents["ghost"] = {"name": "ghost", "pane_id": "p9",
                                "tab_id": "t9", "cwd": self.herd.PROJECT}
        self.assertNotIn("ghost", self.real_live_agents())


if __name__ == "__main__":
    import unittest
    unittest.main()
