#!/usr/bin/env python3
"""herd sweep: read-only machine-clean teardown check. subprocess is
stubbed throughout — no real processes are ever touched."""
import contextlib
import io
import json
import unittest
from unittest import mock

from test_worktree_profile_and_land import HerdBase


LSOF_HEADER = ("COMMAND     PID USER   FD   TYPE DEVICE SIZE/OFF NODE NAME\n")


def completed(stdout, returncode=0):
    m = mock.Mock()
    m.stdout = stdout
    m.returncode = returncode
    return m


class SweepBase(HerdBase):
    def run_sweep(self, pgrep_out="", lsof_out=LSOF_HEADER,
                  pgrep_missing=False, lsof_missing=False):
        def fake_run(argv, **kwargs):
            if argv[0] == "pgrep":
                if pgrep_missing:
                    raise FileNotFoundError("pgrep")
                return completed(pgrep_out, 1 if not pgrep_out else 0)
            if argv[0] == "lsof":
                if lsof_missing:
                    raise FileNotFoundError("lsof")
                return completed(lsof_out)
            raise AssertionError(f"unexpected argv {argv}")

        fake_subprocess = mock.Mock()
        fake_subprocess.run.side_effect = fake_run
        p = mock.patch.object(self.herd, "subprocess", fake_subprocess)
        p.start()
        self.addCleanup(p.stop)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                self.herd.cmd_sweep([])
        except SystemExit as e:
            return e.code, json.loads(buf.getvalue())
        return 0, json.loads(buf.getvalue())

    def check_by_name(self, data, name):
        return next(c for c in data["checks"] if c["name"] == name)


class SweepClean(SweepBase):
    def test_clean_exits_zero(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "old": {"state": "closed", "kind": "muse"}}})
        code, data = self.run_sweep()
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertTrue(data["clean"])
        self.assertEqual(data["strays"], [])
        self.assertTrue(all(c["ok"] is True for c in data["checks"]))

    def test_clean_empty_ledger(self):
        code, data = self.run_sweep()
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "ledger-lanes")["ok"], True)

    def test_pgrep_self_line_dropped(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        code, data = self.run_sweep(
            pgrep_out="99999 pgrep -fl Simulator.app|test\n")
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])

    def test_herdr_and_rapportd_excluded(self):
        lsof = (LSOF_HEADER
                + "herdr     111 me   10u  IPv4 0t0  TCP 127.0.0.1:7777 (LISTEN)\n"
                + "rapportd  222 me    8u  IPv4 0t0  TCP *:65533 (LISTEN)\n")
        code, data = self.run_sweep(lsof_out=lsof)
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])


class SweepDirty(SweepBase):
    def test_dirty_lane_process(self):
        code, data = self.run_sweep(
            pgrep_out="12345 /Applications/Simulator.app/Contents/MacOS/x\n")
        self.assertEqual(code, 4)
        self.assertFalse(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "lane-processes")["ok"], False)
        self.assertEqual(len(data["strays"]), 1)
        self.assertIn("Simulator.app", data["strays"][0])

    def test_dirty_dev_server(self):
        lsof = (LSOF_HEADER
                + "node      333 me   20u  IPv4 0t0  TCP 127.0.0.1:3000 (LISTEN)\n")
        code, data = self.run_sweep(lsof_out=lsof)
        self.assertEqual(code, 4)
        self.assertFalse(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "dev-servers")["ok"], False)
        self.assertEqual(data["strays"], ["node 127.0.0.1:3000"])

    def test_dirty_open_lane(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {
            "impl-x": {"state": "implementing", "kind": "muse"},
            "done-y": {"state": "closed", "kind": "muse"}}})
        code, data = self.run_sweep()
        self.assertEqual(code, 4)
        self.assertFalse(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "ledger-lanes")["ok"], False)
        self.assertEqual(data["strays"], ["lane impl-x state=implementing"])


class SweepMissingTools(SweepBase):
    def test_missing_pgrep_is_unknown_not_failed(self):
        code, data = self.run_sweep(pgrep_missing=True)
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "lane-processes")["ok"], "unknown")

    def test_missing_lsof_is_unknown_not_failed(self):
        code, data = self.run_sweep(lsof_missing=True)
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])
        self.assertEqual(
            self.check_by_name(data, "dev-servers")["ok"], "unknown")


if __name__ == "__main__":
    unittest.main()
