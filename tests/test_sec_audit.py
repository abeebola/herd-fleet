#!/usr/bin/env python3
"""Security-audit regression tests: injection and trust-boundary fixes.

Each test pins a demonstrable trigger (concrete argv or ledger state that
reaches the bug) for a bin/herd hardening fix. Style follows the existing
suite (HerdBase + SystemExit-code + stderr assertions).
"""
import contextlib
import io
import json
import os
import stat
from pathlib import Path
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class SpawnCwd(HerdBase):
    def spawn_dies(self, argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_spawn(argv)
            except SystemExit as e:
                return e.code, err.getvalue()
            except IndexError:
                raise AssertionError("raw IndexError escaped (must die())")
        raise AssertionError("spawn did not die")

    def test_absolute_cwd_outside_project_dies(self):
        code, err = self.spawn_dies(
            ["w1", "--kind", "muse", "--cwd", "/etc"])
        self.assertEqual(code, 1)
        self.assertIn("outside the project", err)

    def test_dotdot_cwd_escaping_project_dies(self):
        code, err = self.spawn_dies(
            ["w1", "--kind", "muse", "--cwd", ".."])
        self.assertEqual(code, 1)
        self.assertIn("outside the project", err)

    def test_cwd_missing_value_dies(self):
        code, err = self.spawn_dies(["w1", "--kind", "muse", "--cwd"])
        self.assertEqual(code, 1)
        self.assertIn("--cwd requires a value", err)

    def test_profile_missing_value_dies(self):
        code, err = self.spawn_dies(
            ["w1", "--kind", "pi", "--profile"])
        self.assertEqual(code, 1)
        self.assertIn("--profile requires a value", err)

    def test_profile_traversal_dies(self):
        code, err = self.spawn_dies(
            ["w1", "--kind", "pi", "--profile", "../evil"])
        self.assertEqual(code, 1)
        self.assertIn("invalid --profile", err)

    def test_profile_absolute_dies(self):
        code, err = self.spawn_dies(
            ["w1", "--kind", "pi", "--profile", "/tmp/x"])
        self.assertEqual(code, 1)
        self.assertIn("invalid --profile", err)


class SendArgs(HerdBase):
    def setUp(self):
        super().setUp()
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "l1": {"kind": "muse", "state": "queued"}}})

    def send_dies(self, argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_send(argv)
            except SystemExit as e:
                return e.code, err.getvalue()
            except IndexError:
                raise AssertionError("raw IndexError escaped (must die())")
        raise AssertionError("send did not die")

    def test_file_missing_value_dies(self):
        code, err = self.send_dies(["l1", "--file"])
        self.assertEqual(code, 1)
        self.assertIn("--file requires a value", err)

    def test_file_unreadable_dies(self):
        code, err = self.send_dies(
            ["l1", "--file", str(self.repo / "nope.md")])
        self.assertEqual(code, 1)
        self.assertIn("cannot read prompt file", err)

    def test_state_missing_value_dies(self):
        code, err = self.send_dies(["l1", "hello", "--state"])
        self.assertEqual(code, 1)
        self.assertIn("--state requires a value", err)


class TriageArgs(HerdBase):
    def triage_dies(self, argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_triage(argv)
            except SystemExit as e:
                return e.code, err.getvalue()
            except IndexError:
                raise AssertionError("raw IndexError escaped (must die())")
        raise AssertionError("triage did not die")

    def test_backlog_missing_value_dies(self):
        findings = self.repo / "findings.json"
        findings.write_text(json.dumps([]))
        code, err = self.triage_dies([str(findings), "--backlog"])
        self.assertEqual(code, 1)
        self.assertIn("--backlog requires a file value", err)

    def test_missing_findings_file_dies(self):
        code, err = self.triage_dies([str(self.repo / "nope.json")])
        self.assertEqual(code, 1)
        self.assertIn("not found", err)

    def test_corrupt_findings_file_dies(self):
        findings = self.repo / "findings.json"
        findings.write_text("{not json")
        code, err = self.triage_dies([str(findings)])
        self.assertEqual(code, 1)
        self.assertIn("cannot read findings file", err)


class NotifyArgs(HerdBase):
    def notify_dies(self, argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_notify(argv)
            except SystemExit as e:
                return e.code, err.getvalue()
            except IndexError:
                raise AssertionError("raw IndexError escaped (must die())")
        raise AssertionError("notify did not die")

    def test_no_title_dies(self):
        code, err = self.notify_dies([])
        self.assertEqual(code, 1)
        self.assertIn("usage", err)

    def test_body_missing_value_dies(self):
        code, err = self.notify_dies(["hi", "--body"])
        self.assertEqual(code, 1)
        self.assertIn("--body requires a value", err)

    def test_sound_missing_value_dies(self):
        code, err = self.notify_dies(["hi", "--sound"])
        self.assertEqual(code, 1)
        self.assertIn("--sound requires a value", err)


class LedgerArgInjection(HerdBase):
    def test_land_refuses_flag_like_branch(self):
        self.write_ledger({"ship_mode": "merge", "lanes": {
            "evil": {"kind": "pi", "state": "reviewed",
                     "branch": "--help", "base": "main"}}})
        real_git = self.herd.git

        def guarded(cwd, *args):
            assert args[:1] != ("merge",), "merge must not run"
            return real_git(cwd, *args)

        err = io.StringIO()
        with mock.patch.object(self.herd, "git",
                               side_effect=guarded), \
                contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_land(["evil"])
            except SystemExit as e:
                self.assertEqual(e.code, 1)
            else:
                raise AssertionError("land did not die")
        self.assertIn("not a plain value", err.getvalue())

    def test_close_refuses_flag_like_tab(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "evil": {"kind": "pi", "state": "queued", "ours": True,
                     "pane": "p1", "tab": "--help"}}})
        calls = []

        def fake_herdr(*args):
            calls.append(args)
            if args[:2] == ("agent", "list"):
                return 0, {}
            return 1, {"raw": "nope"}

        err = io.StringIO()
        with mock.patch.object(self.herd, "herdr",
                               side_effect=fake_herdr), \
                contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_close(["evil"])
            except SystemExit as e:
                self.assertEqual(e.code, 1)
            else:
                raise AssertionError("close did not die")
        self.assertNotIn(("tab", "close", "--help"), calls)
        self.assertIn("not a plain value", err.getvalue())

    def test_close_refuses_relative_worktree_cwd(self):
        # No workspace/tab: close reaches the git-worktree cleanup, where
        # a relative ledger cwd would land in a positional git slot.
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "evil": {"kind": "pi", "state": "queued", "ours": True,
                     "git_worktree": str(self.repo), "cwd": "rel/path"}}})
        err = io.StringIO()
        with mock.patch.object(self.herd, "ensure_server",
                               return_value=False), \
                mock.patch("os.path.isdir", return_value=True), \
                mock.patch.object(self.herd, "git",
                                  wraps=self.herd.git) as g, \
                contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.herd.cmd_close(["evil"])
            except SystemExit as e:
                self.assertEqual(e.code, 1)
            else:
                raise AssertionError("close did not die")
            removals = [c for c in g.call_args_list
                        if "worktree" in c.args[1:]]
            self.assertEqual(removals, [])
        self.assertIn("not absolute", err.getvalue())


class OwnerOnlyFiles(HerdBase):
    def setUp(self):
        super().setUp()
        self.old_umask = os.umask(0o022)
        self.addCleanup(os.umask, self.old_umask)

    def mode(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)

    def test_ledger_is_owner_only(self):
        self.herd.save({"ship_mode": "scratch", "lanes": {}})
        self.assertEqual(self.mode(self.herd.LEDGER), 0o600)

    def test_mutate_keeps_ledger_owner_only(self):
        self.herd.mutate(lambda led: led.setdefault("lanes", {}))
        self.assertEqual(self.mode(self.herd.LEDGER), 0o600)

    def test_ops_memory_is_owner_only(self):
        self.herd.save_ops_memory("n", {"kind": "pi"})
        self.assertEqual(self.mode(self.herd.ops_memory_path()), 0o600)

    def test_send_brief_is_owner_only(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "l1": {"kind": "muse", "state": "queued"}}})
        with mock.patch.object(self.herd, "ensure_server",
                               return_value=False), \
                mock.patch.object(self.herd, "deliver",
                                  return_value=(True, 1, "tail")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.herd.cmd_send(["l1", "hello prompt"])
        brief = self.repo / ".herd" / "briefs" / "brief-l1.md"
        self.assertTrue(brief.is_file())
        self.assertEqual(self.mode(str(brief)), 0o600)


if __name__ == "__main__":
    import unittest
    unittest.main()
