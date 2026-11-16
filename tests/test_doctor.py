#!/usr/bin/env python3
"""herd doctor: read-only preflight reporting what would block a spawn."""
import contextlib
import io
import json
import os
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class DoctorTests(HerdBase):
    def setUp(self):
        super().setUp()
        self.which = {"herdr": "/bin/herdr", "muse": "/bin/muse",
                      "pi": "/bin/pi", "claude": None, "codex": None}
        for name, replacement in [
            ("server_up", lambda: True),
            ("shutil", mock.Mock(**{"which.side_effect":
                                    lambda b: self.which.get(b)})),
            ("ops_skill_dir", lambda: "/skills/herdr-fleet"),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        sentinel = object()
        saved = os.environ.pop("DEEPSEEK_API_KEY", sentinel)
        if saved is not sentinel:
            self.addCleanup(os.environ.__setitem__, "DEEPSEEK_API_KEY", saved)

    def doctor(self):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_doctor([])
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue()), err.getvalue()

    def check(self, result, name):
        return next(c for c in result["checks"] if c["name"] == name)

    def test_all_green_reports_ready(self):
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "k"}):
            code, result, _ = self.doctor()
        self.assertEqual(code, 0)
        self.assertTrue(result["ok"])
        self.assertTrue(result["ready"])
        self.assertTrue(self.check(result, "herdr_server")["ok"])
        self.assertTrue(self.check(result, "backend_muse")["ok"])
        self.assertTrue(self.check(result, "backend_pi")["ok"])
        self.assertTrue(self.check(result, "fleet_skill")["ok"])

    def test_server_down_not_ready(self):
        with mock.patch.object(self.herd, "server_up", lambda: False):
            code, result, _ = self.doctor()
        self.assertEqual(code, 0)
        self.assertFalse(result["ready"])
        self.assertFalse(self.check(result, "herdr_server")["ok"])

    def test_no_backend_not_ready(self):
        self.which.update({"muse": None, "pi": None})
        code, result, _ = self.doctor()
        self.assertEqual(code, 0)
        self.assertFalse(result["ready"])

    def test_missing_skill_not_ready(self):
        with mock.patch.object(self.herd, "ops_skill_dir", lambda: None):
            code, result, _ = self.doctor()
        self.assertEqual(code, 0)
        self.assertFalse(result["ready"])
        self.assertFalse(self.check(result, "fleet_skill")["ok"])

    def test_missing_deepseek_key_still_ready(self):
        code, result, _ = self.doctor()
        self.assertEqual(code, 0)
        self.assertTrue(result["ready"])
        self.assertFalse(self.check(result, "deepseek_key")["ok"])
