#!/usr/bin/env python3
"""herd boots a headless herdr server when none answers, instead of dying
with a raw `tab create failed`. Server-needing verbs ensure it after local
arg validation; pure-local verbs (set/triage/land) and notify's osascript
fallback never probe. `herd ops` additionally hands an interactive terminal
to the TUI after a boot it performed itself."""
import contextlib
import io
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class EnsureServerTests(HerdBase):
    def setUp(self):
        super().setUp()
        self.server_up = True
        self.boots = 0
        self.calls = []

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
            ("live_agents", lambda: {}),
            ("pretrust", lambda *_: None),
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
                               lambda: attached.append(True)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.boots, 1)
        self.assertTrue(any(c[:2] == ("agent", "start") for c in self.calls))
        self.assertEqual(attached, [True])

    def test_ops_no_attach_when_server_was_up(self):
        attached = []
        with mock.patch.object(self.herd, "attach_tui",
                               lambda: attached.append(True)):
            code, out, err = self.run_cmd(self.herd.cmd_ops, [])
        self.assertEqual(code, 0, err)
        self.assertEqual(attached, [])

    def test_attach_execs_only_on_tty(self):
        for tty, want_exec in [(True, 1), (False, 0)]:
            fake_os = mock.Mock()
            fake_sys = mock.Mock()
            fake_sys.stdout.isatty.return_value = tty
            with mock.patch.object(self.herd, "os", fake_os), \
                    mock.patch.object(self.herd, "sys", fake_sys):
                self.herd.attach_tui()
            self.assertEqual(fake_os.execvp.call_count, want_exec)

    def test_set_needs_no_server(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        code, out, err = self.run_cmd(self.herd.cmd_set,
                                      ["ship_mode", "merge"])
        self.assertEqual(code, 0, err)
        self.assertFalse(any(c[:2] == ("agent", "list")
                             for c in self.calls))


if __name__ == "__main__":
    import unittest
    unittest.main()
