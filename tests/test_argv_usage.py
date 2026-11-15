#!/usr/bin/env python3
"""Bare-verb arg guards: every verb that takes a positional must die with a
usage error (exit 1, no traceback) when it is missing — never IndexError."""
import contextlib
import io

from test_worktree_profile_and_land import HerdBase


class BareVerbUsage(HerdBase):
    def run_cmd(self, func, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                func(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def assert_usage(self, func, argv):
        code, _, err = self.run_cmd(func, argv)
        self.assertEqual(code, 1, f"{func.__name__} {argv}")
        self.assertIn("usage", err, f"{func.__name__} {argv}")
        self.assertNotIn("Traceback", err, f"{func.__name__} {argv}")

    def test_send_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_send, [])

    def test_send_flag_first_prints_usage(self):
        self.assert_usage(self.herd.cmd_send, ["--file", "prompt.md"])

    def test_spawn_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_spawn, [])

    def test_spawn_flag_first_prints_usage(self):
        self.assert_usage(self.herd.cmd_spawn, ["--kind", "muse"])

    def test_land_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_land, [])

    def test_close_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_close, [])

    def test_triage_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_triage, [])

    def test_triage_flag_first_prints_usage(self):
        self.assert_usage(self.herd.cmd_triage, ["--backlog", "backlog.md"])

    def test_set_flag_first_prints_usage(self):
        self.assert_usage(self.herd.cmd_set, ["--bogus"])

    def test_set_bare_prints_usage(self):
        self.assert_usage(self.herd.cmd_set, [])

    def test_set_ship_mode_without_value_dies(self):
        code, _, err = self.run_cmd(self.herd.cmd_set, ["ship_mode"])
        self.assertEqual(code, 1)
        self.assertIn("ship_mode requires a value", err)
        self.assertNotIn("Traceback", err)

    def test_set_muse_model_without_value_dies(self):
        # Regression pin only: this guard pre-dates the bare-verb fix.
        code, _, err = self.run_cmd(self.herd.cmd_set, ["muse_model"])
        self.assertEqual(code, 1)
        self.assertIn("muse_model requires a value", err)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    import unittest
    unittest.main()
