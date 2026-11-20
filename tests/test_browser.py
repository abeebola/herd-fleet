#!/usr/bin/env python3
"""herd browser: managed headed-Chrome harness. subprocess and the real
Chrome are stubbed throughout — no real browsers start, no real processes
are ever signaled. Stop-safety is pinned by faking /proc-style command
lines, not by touching the live process table."""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from test_sweep import SweepBase
from test_worktree_profile_and_land import HerdBase


def run_cmd(herd, func, argv):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            func(argv)
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class BrowserBase(HerdBase):
    def setUp(self):
        super().setUp()
        # Never touch the live process table: every test fakes command
        # lines explicitly. The default fake says "no such process".
        p = mock.patch.object(self.herd, "_proc_cmdline",
                              return_value=None)
        p.start()
        self.addCleanup(p.stop)


class BrowserStart(BrowserBase):
    def start(self, argv, dubbed_pid=4242):
        """Run browser start with launch + readiness stubbed."""
        with mock.patch.object(self.herd, "find_chrome_binary",
                               return_value="/bin/fake-chrome"), \
             mock.patch.object(self.herd, "browser_launch_chrome",
                               return_value=dubbed_pid) as launched, \
             mock.patch.object(self.herd, "browser_wait_ready",
                               return_value=True), \
             mock.patch.object(self.herd, "browser_port_free",
                               return_value=True):
            code, out, err = run_cmd(self.herd, self.herd.cmd_browser,
                                     ["start"] + argv)
        return code, json.loads(out), err, launched

    def test_headed_is_default(self):
        code, data, _, launched = self.start(["--lane", "peer-a"])
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertFalse(data["headless"])
        self.assertEqual(data["port"], 9222)
        self.assertEqual(data["pid"], 4242)
        self.assertEqual(data["cdp"], "http://127.0.0.1:9222")
        self.assertEqual(data["lane"], "peer-a")
        # headless=False rides into the launcher
        _, _, _, headless, _ = launched.call_args[0]
        self.assertFalse(headless)
        rec = self.read_ledger()["browsers"][data["id"]]
        self.assertEqual(rec["port"], 9222)
        self.assertEqual(rec["pid"], 4242)
        self.assertEqual(rec["lane"], "peer-a")
        self.assertTrue(rec["profile"].startswith(
            os.path.join(str(self.repo), ".herd", "browsers")))
        # scratch profile, never the captain's
        self.assertNotIn("Chrome", rec["profile"].split("browsers")[0])

    def test_headless_flag(self):
        code, data, _, launched = self.start(["--headless"])
        self.assertEqual(code, 0)
        self.assertTrue(data["headless"])
        _, _, _, headless, _ = launched.call_args[0]
        self.assertTrue(headless)

    def test_explicit_port(self):
        code, data, _, _ = self.start(["--port", "9330"])
        self.assertEqual(code, 0)
        self.assertEqual(data["port"], 9330)

    def test_second_start_takes_next_port(self):
        _, first, _, _ = self.start(["--lane", "a"])
        with mock.patch.object(
                self.herd, "browser_is_live",
                side_effect=lambda rec: rec.get("pid") is not None):
            code, second, _, _ = self.start(["--lane", "b"])
        self.assertEqual(code, 0)
        self.assertEqual(first["port"], 9222)
        self.assertEqual(second["port"], 9223)
        self.assertNotEqual(first["id"], second["id"])

    def test_alloc_skips_live_harness_port(self):
        led = {"ship_mode": "scratch", "lanes": {},
               "browsers": {"chrome-9222": {"id": "chrome-9222",
                                            "port": 9222, "pid": 111,
                                            "profile": "/scratch/p",
                                            "lane": "", "headless": True,
                                            "cdp": "http://127.0.0.1:9222"}}}
        with mock.patch.object(self.herd, "browser_is_live",
                               return_value=True), \
             mock.patch.object(self.herd, "browser_port_free",
                               return_value=True):
            self.assertEqual(self.herd.browser_alloc_port(led), 9223)

    def test_alloc_explicit_live_port_refused(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}, "browsers": {
            "other-9222": {"id": "other-9222", "port": 9222, "pid": 111,
                           "profile": "/scratch/p", "lane": "other"}}})
        with mock.patch.object(self.herd, "browser_is_live",
                               return_value=True), \
             mock.patch.object(self.herd, "find_chrome_binary",
                               return_value="/bin/fake-chrome"):
            code, _, err = run_cmd(self.herd, self.herd.cmd_browser,
                                   ["start", "--port", "9222"])
        self.assertEqual(code, 1)
        self.assertIn("already held", err)

    def test_headed_headless_conflict(self):
        code, _, err = run_cmd(self.herd, self.herd.cmd_browser,
                               ["start", "--headed", "--headless"])
        self.assertEqual(code, 1)
        self.assertIn("conflict", err)

    def test_bare_browser_prints_usage(self):
        code, _, err = run_cmd(self.herd, self.herd.cmd_browser, [])
        self.assertEqual(code, 1)
        self.assertIn("usage", err)

    def test_unknown_verb(self):
        code, _, err = run_cmd(self.herd, self.herd.cmd_browser, ["fly"])
        self.assertEqual(code, 1)
        self.assertIn("start|stop|list", err)

    def test_failed_launch_unrecords(self):
        with mock.patch.object(self.herd, "find_chrome_binary",
                               return_value="/bin/fake-chrome"), \
             mock.patch.object(self.herd, "browser_launch_chrome",
                               side_effect=RuntimeError("no X display")):
            code, _, err = run_cmd(self.herd, self.herd.cmd_browser,
                                   ["start", "--lane", "zz"])
        self.assertEqual(code, 1)
        self.assertIn("browser start failed", err)
        self.assertEqual(self.read_ledger().get("browsers", {}), {})

    def test_unready_endpoint_kills_and_unrecords(self):
        killed = []
        with mock.patch.object(self.herd, "find_chrome_binary",
                               return_value="/bin/fake-chrome"), \
             mock.patch.object(self.herd, "browser_launch_chrome",
                               return_value=4242), \
             mock.patch.object(self.herd, "browser_wait_ready",
                               return_value=False), \
             mock.patch.object(self.herd, "browser_pid_owns_profile",
                               return_value=True), \
             mock.patch("os.kill",
                        side_effect=lambda pid, sig: killed.append(pid)):
            code, _, err = run_cmd(self.herd, self.herd.cmd_browser,
                                   ["start"])
        self.assertEqual(code, 1)
        self.assertIn("did not answer CDP", err)
        self.assertEqual(killed, [4242])
        self.assertEqual(self.read_ledger().get("browsers", {}), {})


class BrowserStop(BrowserBase):
    REC = {"id": "peer-a-9222", "port": 9222, "pid": 4242,
           "profile": "PROF", "lane": "peer-a", "headless": False,
           "cdp": "http://127.0.0.1:9222"}

    def write_rec(self, **over):
        rec = dict(self.REC)
        rec.update(over)
        rec["profile"] = os.path.join(str(self.repo), ".herd", "browsers",
                                      "profiles", rec["id"])
        os.makedirs(rec["profile"])
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "browsers": {rec["id"]: rec}})
        return rec

    def stop(self, argv, cmdline):
        """Run browser stop with a faked command line for every PID."""
        def fake_cmdline(pid):
            return cmdline.get(int(pid))
        killed = []

        def fake_kill(pid, sig):
            killed.append((pid, sig))
            cmdline.pop(int(pid), None)  # the process dies
        with mock.patch.object(self.herd, "_proc_cmdline",
                               side_effect=fake_cmdline), \
             mock.patch("os.kill", side_effect=fake_kill):
            code, out, err = run_cmd(self.herd, self.herd.cmd_browser,
                                     ["stop"] + argv)
        return code, (json.loads(out) if out.strip() else None), err, killed

    def test_stop_kills_only_matching_profile(self):
        rec = self.write_rec()
        live = ("/Applications/Google Chrome.app/Contents/MacOS/Google "
                f"Chrome --user-data-dir={rec['profile']} "
                "--remote-debugging-port=9222 about:blank")
        code, data, _, killed = self.stop([rec["id"]], {4242: live})
        self.assertEqual(code, 0)
        self.assertEqual(data, {"ok": True, "stopped": [rec["id"]],
                                "gone": []})
        self.assertTrue(any(k == (4242, 15) for k in killed),
                        f"expected SIGTERM to 4242, got {killed}")
        self.assertEqual(self.read_ledger().get("browsers", {}), {})
        self.assertFalse(os.path.exists(rec["profile"]))

    def test_stop_by_lane_and_flag(self):
        for argv in (["peer-a"], ["--lane", "peer-a"], ["9222"]):
            rec = self.write_rec()
            live = f"chrome --user-data-dir={rec['profile']} x"
            code, data, _, _ = self.stop(argv, {4242: live})
            self.assertEqual(code, 0, argv)
            self.assertEqual(data["stopped"], [rec["id"]], argv)

    def test_stop_refuses_reused_pid(self):
        """The recorded PID now runs the captain's own Chrome (or any
        other process): stop must refuse, killing nothing."""
        rec = self.write_rec()
        captain = ("/Applications/Google Chrome.app/Contents/MacOS/Google "
                   "Chrome --user-data-dir=/Users/captain/Library/Application "
                   "Support/Google/Chrome --remote-debugging-port=9999")
        code, data, err, killed = self.stop([rec["id"]], {4242: captain})
        self.assertEqual(code, 4)
        self.assertIsNone(data)
        self.assertIn("refusing", err)
        self.assertEqual(killed, [])
        # record kept for hand inspection, captain's Chrome untouched
        self.assertIn(rec["id"], self.read_ledger()["browsers"])

    def test_stop_refuses_unrecorded_live_pid(self):
        self.write_rec()
        code, data, err, killed = self.stop(["7777"], {7777: "some daemon"})
        self.assertEqual(code, 4)
        self.assertIsNone(data)
        self.assertIn("not a recorded harness browser", err)
        self.assertEqual(killed, [])

    def test_stop_unknown_dead_pid(self):
        self.write_rec()
        code, data, err, killed = self.stop(["7777"], {})
        self.assertEqual(code, 1)
        self.assertIn("unknown browser", err)
        self.assertEqual(killed, [])

    def test_stop_dead_record_reports_gone(self):
        rec = self.write_rec()
        code, data, _, killed = self.stop([rec["id"]], {})
        self.assertEqual(code, 0)
        self.assertEqual(data, {"ok": True, "stopped": [], "gone": [rec["id"]]})
        self.assertEqual(killed, [])
        self.assertEqual(self.read_ledger().get("browsers", {}), {})

    def test_stop_all_kills_only_live(self):
        prof_a = os.path.join(str(self.repo), ".herd", "browsers",
                              "profiles", "a-9222")
        prof_b = os.path.join(str(self.repo), ".herd", "browsers",
                              "profiles", "b-9223")
        os.makedirs(prof_a)
        os.makedirs(prof_b)
        self.write_ledger({"ship_mode": "scratch", "lanes": {}, "browsers": {
            "a-9222": dict(self.REC, id="a-9222", port=9222, pid=4242,
                           profile=prof_a, lane="a"),
            "b-9223": dict(self.REC, id="b-9223", port=9223, pid=4243,
                           profile=prof_b, lane="b")}})
        live = f"chrome --user-data-dir={prof_a} x"
        code, data, _, killed = self.stop(["all"], {4242: live})
        self.assertEqual(code, 0)
        self.assertEqual(data["stopped"], ["a-9222"])
        self.assertEqual(data["gone"], ["b-9223"])
        self.assertTrue(any(k[0] == 4242 for k in killed))
        self.assertFalse(any(k[0] == 4243 for k in killed))

    def test_stop_never_deletes_outside_scratch_root(self):
        rec = self.write_rec()
        rec["profile"] = "/tmp/not-ours"
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "browsers": {rec["id"]: rec}})
        os.makedirs("/tmp/not-ours", exist_ok=True)
        try:
            live = "chrome --user-data-dir=/tmp/not-ours x"
            code, data, _, _ = self.stop([rec["id"]], {4242: live})
            self.assertEqual(code, 0)
            self.assertTrue(os.path.isdir("/tmp/not-ours"))
        finally:
            os.rmdir("/tmp/not-ours")

    def test_list_reports_liveness(self):
        rec = self.write_rec()
        live = f"chrome --user-data-dir={rec['profile']} x"
        with mock.patch.object(
                self.herd, "_proc_cmdline",
                side_effect=lambda pid: live if int(pid) == 4242 else None):
            code, out, _ = run_cmd(self.herd, self.herd.cmd_browser, ["list"])
        self.assertEqual(code, 0)
        rows = json.loads(out)["browsers"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["live"])
        self.assertEqual(rows[0]["cdp"], "http://127.0.0.1:9222")


class BrowserSweep(SweepBase):
    def ledger_with(self, rec):
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "browsers": {rec["id"]: rec}})

    def test_live_harness_browser_dirties_sweep(self):
        rec = {"id": "peer-a-9222", "port": 9222, "pid": 4242,
               "profile": "/scratch/p", "lane": "peer-a"}
        self.ledger_with(rec)
        with mock.patch.object(self.herd, "browser_is_live",
                               return_value=True):
            code, data = self.run_sweep()
        self.assertEqual(code, 4)
        self.assertFalse(data["clean"])
        check = self.check_by_name(data, "harness-browsers")
        self.assertFalse(check["ok"])
        self.assertIn("peer-a-9222", check["detail"])
        self.assertTrue(any("peer-a-9222" in s for s in data["strays"]))

    def test_recorded_pid_not_double_reported_as_stray(self):
        rec = {"id": "peer-a-9222", "port": 9222, "pid": 4242,
               "profile": "/scratch/p", "lane": "peer-a"}
        self.ledger_with(rec)
        pgrep = ("4242 /Applications/Google Chrome.app/Contents/MacOS/Google "
                 "Chrome --remote-debugging-port=9222\n"
                 "4243 Google Chrome Helper --type=renderer "
                 "--user-data-dir=/scratch/p --remote-debugging-port=9222\n")
        with mock.patch.object(self.herd, "browser_is_live",
                               return_value=True):
            code, data = self.run_sweep(pgrep_out=pgrep)
        procs = self.check_by_name(data, "lane-processes")
        self.assertTrue(procs["ok"])
        harness = self.check_by_name(data, "harness-browsers")
        self.assertFalse(harness["ok"])
        self.assertEqual(code, 4)

    def test_foreign_remote_debugging_port_still_flagged(self):
        pgrep = "9999 /usr/bin/google-chrome --remote-debugging-port=9333\n"
        code, data = self.run_sweep(pgrep_out=pgrep)
        self.assertEqual(code, 4)
        procs = self.check_by_name(data, "lane-processes")
        self.assertFalse(procs["ok"])

    def test_dead_record_keeps_sweep_clean(self):
        rec = {"id": "peer-a-9222", "port": 9222, "pid": 4242,
               "profile": "/scratch/p", "lane": "peer-a"}
        self.ledger_with(rec)
        with mock.patch.object(self.herd, "browser_is_live",
                               return_value=False):
            code, data = self.run_sweep()
        self.assertEqual(code, 0)
        self.assertTrue(data["clean"])
        self.assertTrue(self.check_by_name(
            data, "harness-browsers")["ok"])


if __name__ == "__main__":
    unittest.main()
