#!/usr/bin/env python3
"""herd boots a headless herdr server when none answers, instead of dying
with a raw `tab create failed`. Server-needing verbs ensure it after local
arg validation; pure-local verbs (set/triage/land) and notify's osascript
fallback never probe. `herd ops` additionally hands an interactive terminal
to the TUI after a boot it performed itself."""
import contextlib
import io
import json
import os
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class EnsureServerTests(HerdBase):
    def setUp(self):
        super().setUp()
        self.server_up = True
        self.boots = 0
        self.calls = []
        self.agents = {}

        def fake_herdr(*args):
            self.calls.append(args)
            if args[:2] == ("agent", "list"):
                if self.server_up:
                    return 0, {"result": {"agents": []}}
                return 1, {"error": {
                    "code": "server_not_running",
                    "message": "no herdr server is running"}}
            if args[:2] == ("tab", "create"):
                return 0, {"result": {"root_pane": {"pane_id": "p1"},
                                      "tab": {"tab_id": "t1"}}}
            return 0, {}

        def fake_boot():
            self.boots += 1
            self.server_up = True

        for name, replacement in [
            ("herdr", fake_herdr),
            ("_boot_server", fake_boot),
            ("live_agents", lambda: self.agents),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_a, **_k:
             "muse-spark-1.3-contributor muse-spark-1.2 "
             "muse-wonder-1.0 deepseek-flash"),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_cmd(self, func, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                func(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_noop_when_server_already_up(self):
        self.assertFalse(self.herd.ensure_server())
        self.assertEqual(self.boots, 0)

    def test_other_errors_fail_open_without_booting(self):
        def busy(*args):
            if args[:2] == ("agent", "list"):
                return 1, {"error": {"code": "agent_not_found"}}
            return 0, {}
        with mock.patch.object(self.herd, "herdr", busy):
            self.assertFalse(self.herd.ensure_server())
        self.assertEqual(self.boots, 0)

    def test_boots_when_down_then_reports_up(self):
        self.server_up = False
        self.assertTrue(self.herd.ensure_server())
        self.assertEqual(self.boots, 1)
        self.assertTrue(self.herd.server_up())

    def test_dies_when_boot_never_answers(self):
        self.server_up = False
        with mock.patch.object(self.herd, "_boot_server", lambda: None):
            with self.assertRaises(SystemExit) as ctx:
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.herd.ensure_server(timeout=0.1)
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("herdr server", err.getvalue())

    def test_missing_binary_dies_with_install_hint(self):
        def explode(*args):
            raise FileNotFoundError("herdr")
        with mock.patch.object(self.herd, "herdr", explode), \
                mock.patch.object(self.herd, "_boot_server", explode):
            with self.assertRaises(SystemExit) as ctx:
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.herd.ensure_server()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("PATH", err.getvalue())

    def test_ops_boots_then_attaches(self):
        self.server_up = False
        attached = []
        with mock.patch.object(self.herd, "attach_tui",
                               lambda tab: attached.append(tab)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.boots, 1)
        self.assertTrue(any(c[:2] == ("agent", "start") for c in self.calls))
        self.assertEqual(attached, ["t1"])

    def test_ops_attaches_on_create_without_boot(self):
        attached = []
        with mock.patch.object(self.herd, "attach_tui",
                               lambda tab: attached.append(tab)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(attached, ["t1"])

    def test_ops_attaches_on_adopt(self):
        self.agents["ops"] = {"name": "ops", "agent": "muse",
                              "pane_id": "w1:p9", "tab_id": "w1:t9",
                              "cwd": str(self.repo)}
        attached = []
        with mock.patch.object(self.herd, "attach_tui",
                               lambda tab: attached.append(tab)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(attached, ["w1:t9"])

    def attach_mocks(self, tty=True, in_herdr=False, attached=False):
        fake_os = mock.Mock()
        fake_os.environ.get.return_value = "1" if in_herdr else None
        fake_sys = mock.Mock()
        fake_sys.stdout.isatty.return_value = tty
        return (mock.patch.object(self.herd, "os", fake_os),
                mock.patch.object(self.herd, "sys", fake_sys),
                mock.patch.object(self.herd, "tui_attached",
                                  return_value=attached),
                fake_os)

    def test_attach_execs_only_on_tty_outside_herdr(self):
        cases = [(True, False, 1), (False, False, 0), (True, True, 0)]
        for tty, in_herdr, want_exec in cases:
            p_os, p_sys, p_att, fake_os = self.attach_mocks(
                tty=tty, in_herdr=in_herdr)
            with p_os, p_sys, p_att:
                self.herd.attach_tui("t1")
            self.assertEqual(fake_os.execvp.call_count, want_exec)

    def test_attach_focuses_ops_tab_before_exec(self):
        p_os, p_sys, p_att, fake_os = self.attach_mocks()
        with p_os, p_sys, p_att:
            self.herd.attach_tui("w1:t9")
        self.assertIn(("tab", "focus", "w1:t9"), self.calls)
        fake_os.execvp.assert_called_once_with("herdr", ["herdr"])

    def test_attach_skips_when_tui_already_attached(self):
        p_os, p_sys, p_att, fake_os = self.attach_mocks(attached=True)
        with p_os, p_sys, p_att:
            self.herd.attach_tui("w1:t9")
        fake_os.execvp.assert_not_called()
        self.assertNotIn(("tab", "focus", "w1:t9"), self.calls)

    def test_etime_seconds_parses_ps_shapes(self):
        parse = self.herd._etime_seconds
        self.assertEqual(parse("00:04"), 4)
        self.assertEqual(parse("01:02:03"), 3723)
        self.assertEqual(parse("2-03:04:05"), 2 * 86400 + 11045)
        with self.assertRaises(ValueError):
            parse("???")

    def tui_attached_with(self, ps_out, euid=501):
        out = mock.Mock()
        out.stdout = ps_out
        with mock.patch.object(self.herd, "subprocess") as sub, \
                mock.patch.object(self.herd.os, "geteuid",
                                  return_value=euid):
            sub.run.return_value = out
            return self.herd.tui_attached()

    def test_tui_attached_sees_old_client(self):
        self.assertTrue(self.tui_attached_with(
            "100 01:10:00 501 /opt/homebrew/bin/herdr server\n"
            "200 00:10:00 501 /opt/homebrew/bin/herdr\n"))

    def test_tui_attached_ignores_server_transients_and_others(self):
        self.assertFalse(self.tui_attached_with(
            "100 01:10:00 501 /opt/homebrew/bin/herdr server\n"
            "201 00:00:00 501 herdr agent list\n"
            "202 00:10:00 502 herdr\n"))
        self.assertFalse(self.tui_attached_with(""))

    def test_tui_attached_fails_open(self):
        with mock.patch.object(self.herd, "subprocess") as sub:
            sub.run.side_effect = FileNotFoundError("ps")
            self.assertFalse(self.herd.tui_attached())

    def test_ops_creates_workspace_on_virgin_server(self):
        calls = []

        def scripted(*args):
            calls.append(args)
            if args[:2] == ("tab", "create"):
                n = sum(c[:2] == ("tab", "create") for c in calls)
                if n == 1:
                    return 1, {"error": {"code": "workspace_not_found"}}
                return 0, {"result": {"root_pane": {"pane_id": "p1"},
                                      "tab": {"tab_id": "t1"}}}
            if args[:2] == ("workspace", "create"):
                return 0, {"result": {}}
            return 0, {}

        with mock.patch.object(self.herd, "herdr", scripted):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        made = [c for c in calls if c[:2] == ("workspace", "create")]
        self.assertEqual(len(made), 1)
        self.assertIn(str(self.repo), made[0])
        # Virgin-server retry labels the workspace tab with the scoped name.
        self.assertIn(self.herd.ops_agent_name(), made[0])
        tabs = [c for c in calls if c[:2] == ("tab", "create")]
        self.assertEqual(len(tabs), 2)
        self.assertTrue(any(c[:2] == ("agent", "start") for c in calls))

    def test_no_workspace_retry_with_explicit_workspace(self):
        def virgin(*args):
            self.calls.append(args)
            if args[:2] in (("tab", "create"), ("workspace", "create")):
                return 1, {"error": {"code": "workspace_not_found"}}
            return 0, {}

        with mock.patch.object(self.herd, "herdr", virgin), \
                mock.patch.object(self.herd, "WORKSPACE", "w9"):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 1)
        self.assertIn("workspace_not_found", err)
        self.assertFalse(any(c[:2] == ("workspace", "create")
                             for c in self.calls))

    def reclaim_fake(self, tabs, panes, start=(0, {})):
        calls = []

        def scripted(*args):
            calls.append(args)
            if args[:2] == ("tab", "list"):
                return 0, {"result": {"tabs": tabs}}
            if args[:2] == ("pane", "list"):
                if isinstance(panes, tuple):
                    return panes
                return 0, {"result": {"panes": panes}}
            if args[:2] == ("agent", "start"):
                return start
            if args[:2] == ("tab", "create"):
                return 0, {"result": {"root_pane": {"pane_id": "p1"},
                                      "tab": {"tab_id": "t1"}}}
            return 0, {}

        return scripted, calls

    def test_ops_reclaims_newest_dead_ops_tab(self):
        tabs = [{"tab_id": "w1:t2", "label": "ops", "number": 2},
                {"tab_id": "w1:t1", "label": "1", "number": 1},
                {"tab_id": "w1:t4", "label": "ops", "number": 4}]
        panes = [{"pane_id": "w1:p2", "tab_id": "w1:t2",
                  "cwd": str(self.repo)},
                 {"pane_id": "w1:p4", "tab_id": "w1:t4",
                  "cwd": str(self.repo), "focused": True}]
        scripted, calls = self.reclaim_fake(tabs, panes)
        attached = []
        with mock.patch.object(self.herd, "herdr", scripted), \
                mock.patch.object(self.herd, "attach_tui",
                                  lambda tab: attached.append(tab)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["reclaimed"])
        self.assertEqual((result["tab"], result["pane"]),
                         ("w1:t4", "w1:p4"))
        self.assertFalse(any(c[:2] == ("tab", "create") for c in calls))
        starts = [c for c in calls if c[:2] == ("agent", "start")]
        self.assertEqual(len(starts), 1)
        self.assertIn("w1:p4", starts[0])
        self.assertEqual(attached, ["w1:t4"])

    def test_ops_skips_claimed_ops_tab(self):
        self.agents["w1"] = {"name": "w1", "tab_id": "w1:t4"}
        tabs = [{"tab_id": "w1:t2", "label": "ops", "number": 2},
                {"tab_id": "w1:t4", "label": "ops", "number": 4}]
        panes = [{"pane_id": "w1:p2", "tab_id": "w1:t2",
                  "cwd": str(self.repo)},
                 {"pane_id": "w1:p4", "tab_id": "w1:t4",
                  "cwd": str(self.repo)}]
        scripted, calls = self.reclaim_fake(tabs, panes)
        with mock.patch.object(self.herd, "herdr", scripted):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["tab"], "w1:t2")

    def test_ops_reclaim_start_failure_dies_leaving_tab(self):
        tabs = [{"tab_id": "w1:t4", "label": "ops", "number": 4}]
        panes = [{"pane_id": "w1:p4", "tab_id": "w1:t4",
                  "cwd": str(self.repo)}]
        scripted, calls = self.reclaim_fake(
            tabs, panes, start=(1, {"error": {"code": "killed"}}))
        with mock.patch.object(self.herd, "herdr", scripted):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 1)
        self.assertIn("agent start failed", err)
        self.assertFalse(any(c[:2] == ("tab", "create") for c in calls))
        self.assertFalse(any(c[:2] == ("tab", "close") for c in calls))

    def test_ops_no_usable_pane_falls_to_create(self):
        tabs = [{"tab_id": "w1:t4", "label": "ops", "number": 4}]
        scripted, calls = self.reclaim_fake(
            tabs, (1, {"error": {"code": "gone"}}))
        with mock.patch.object(self.herd, "herdr", scripted):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertNotIn("reclaimed", out)
        self.assertTrue(any(c[:2] == ("tab", "create") for c in calls))

    def test_muse_roster_runs_unsandboxed(self):
        # The daemon socket sits outside any sandbox; a sandboxed muse
        # agent cannot drive herd at all (observed: Operation not
        # permitted on every daemon call, with escalation unavailable
        # because approval is off). Approval is already off, so the
        # sandbox subtracts capability without adding containment the
        # fleet relies on (containment is worktrees + review gates).
        self.assertIn("--disable-sandbox", self.herd.KIND_ARGS["muse"])

    def test_set_needs_no_server(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        code, out, err = self.run_cmd(self.herd.cmd_set,
                                      ["ship_mode", "merge"])
        self.assertEqual(code, 0, err)
        self.assertFalse(any(c[:2] == ("agent", "list")
                             for c in self.calls))


class TuiSessionScopeTests(HerdBase):
    """Each herdr session attaches its own viewer: another session's TUI
    never blocks this session's attach (and vice versa)."""

    def tui(self, ps_out, session=None):
        out = mock.Mock()
        out.stdout = ps_out
        with mock.patch.object(self.herd, "subprocess") as sub, \
                mock.patch.object(self.herd.os, "geteuid",
                                  return_value=501):
            sub.run.return_value = out
            return self.herd.tui_attached(session)

    def test_default_ignores_named_session_client(self):
        ps = ("100 01:10:00 501 /opt/homebrew/bin/herdr server\n"
              "200 00:10:00 501 /opt/homebrew/bin/herdr --session blue\n")
        self.assertFalse(self.tui(ps))
        self.assertTrue(self.tui(ps, "blue"))
        self.assertFalse(self.tui(ps, "green"))

    def test_named_ignores_default_client(self):
        ps = "200 00:10:00 501 /opt/homebrew/bin/herdr\n"
        self.assertTrue(self.tui(ps))
        self.assertFalse(self.tui(ps, "blue"))

    def test_session_server_never_counts_as_client(self):
        ps = ("100 01:10:00 501 /opt/homebrew/bin/herdr server\n"
              "101 01:10:00 501 /opt/homebrew/bin/herdr --session blue "
              "server\n")
        self.assertFalse(self.tui(ps))
        self.assertFalse(self.tui(ps, "blue"))

    def test_server_named_session_client_is_seen(self):
        # A session literally named `server` still has a visible viewer;
        # only the exact server argv is excluded as a daemon.
        ps = "200 00:10:00 501 /opt/homebrew/bin/herdr --session server\n"
        self.assertTrue(self.tui(ps, "server"))
        self.assertFalse(self.tui(ps))
        daemon = ("200 00:10:00 501 /opt/homebrew/bin/herdr "
                  "--session server server\n")
        self.assertFalse(self.tui(daemon, "server"))
        self.assertFalse(self.tui(daemon))

    def test_default_name_matches_plain_viewer(self):
        # `--session default` addresses the default server, so its query
        # sees the plain `herdr` viewer too.
        ps = "200 00:10:00 501 /opt/homebrew/bin/herdr\n"
        self.assertTrue(self.tui(ps, "default"))
        ps = ("200 00:10:00 501 /opt/homebrew/bin/herdr\n"
              "201 00:10:00 501 /opt/homebrew/bin/herdr --session default\n")
        self.assertTrue(self.tui(ps, "default"))
        self.assertTrue(self.tui(ps))

    def attach(self, session=None, ps_out="", env_session=None):
        calls = []
        euid = self.herd.os.geteuid()
        out = mock.Mock()
        out.stdout = ps_out % euid if ps_out else ""
        fake_os = mock.Mock()
        fake_os.environ.get.side_effect = (
            lambda k, d=None: env_session if k == "HERD_SESSION" else None)
        fake_os.geteuid.return_value = euid
        # The real tui_attached runs here: basename must behave.
        fake_os.path.basename.side_effect = lambda p: os.path.basename(p)
        fake_os.execvp = mock.Mock()
        fake_sys = mock.Mock()
        fake_sys.stdout.isatty.return_value = True
        self.herd.CLI_SESSION = session
        try:
            with mock.patch.object(self.herd, "os", fake_os), \
                    mock.patch.object(self.herd, "sys", fake_sys), \
                    mock.patch.object(self.herd, "subprocess") as sub, \
                    mock.patch.object(self.herd, "herdr",
                                      lambda *a: (calls.append(a), (0, {}))[1]):
                sub.run.return_value = out
                self.herd.attach_tui("t9")
        finally:
            self.herd.CLI_SESSION = None
        return fake_os.execvp, calls

    def test_attach_proceeds_despite_other_session_viewer(self):
        ps = "200 00:10:00 %s /opt/homebrew/bin/herdr --session blue\n"
        execvp, _ = self.attach(session=None, ps_out=ps)
        execvp.assert_called_once_with("herdr", ["herdr"])

    def test_session_attach_proceeds_despite_default_viewer(self):
        ps = "200 00:10:00 %s /opt/homebrew/bin/herdr\n"
        execvp, _ = self.attach(session="blue", ps_out=ps)
        execvp.assert_called_once_with("herdr", ["herdr", "--session",
                                                 "blue"])

    def test_session_attach_blocked_by_same_session_viewer(self):
        ps = "200 00:10:00 %s /opt/homebrew/bin/herdr --session blue\n"
        execvp, _ = self.attach(session="blue", ps_out=ps)
        execvp.assert_not_called()

    def test_session_env_ignored_outside_ops(self):
        # HERD_SESSION scopes `ops` only (cmd_ops folds it into
        # CLI_SESSION): a bare attach never consults the env.
        execvp, _ = self.attach(session=None, ps_out="",
                                env_session="green")
        execvp.assert_called_once_with("herdr", ["herdr"])


if __name__ == "__main__":
    import unittest
    unittest.main()
