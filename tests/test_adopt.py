#!/usr/bin/env python3
"""herd adopt: record a live agent as a lane so send/watch work, without
starting anything."""
import contextlib
import io
import json
from unittest import mock

from test_worktree_profile_and_land import HerdBase


class AdoptTests(HerdBase):
    def setUp(self):
        super().setUp()
        self.agents = {}

        def fake_herdr(*args):
            if args[:2] == ("agent", "list"):
                return 0, {"result": {"agents": list(self.agents.values())}}
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: dict(self.agents)),
        ]:
            patcher = mock.patch.object(self.herd, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def adopt(self, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.herd.cmd_adopt(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def live(self, name, kind="muse", cwd=None, pane="p1", tab="t1"):
        self.agents[name] = {"name": name, "agent": kind, "pane_id": pane,
                             "tab_id": tab,
                             "cwd": cwd or str(self.repo)}

    def test_adopt_by_name_records_lane(self):
        self.live("helper")
        code, out, err = self.adopt(["helper", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["adopted"])
        self.assertEqual((result["pane"], result["tab"]), ("p1", "t1"))
        rec = json.loads((self.repo / ".herd" / "ledger.json")
                         .read_text())["lanes"]["helper"]
        self.assertEqual(rec["kind"], "muse")
        self.assertFalse(rec["ours"])
        self.assertIn("close will refuse", err)

    def test_adopt_by_pane(self):
        self.live("helper", pane="p9", tab="t9")
        code, out, err = self.adopt(["helper", "--pane", "p9"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["pane"], "p9")

    def test_adopt_pane_name_mismatch_dies(self):
        self.live("helper", pane="p9")
        code, _, err = self.adopt(["other", "--pane", "p9"])
        self.assertEqual(code, 1)
        self.assertIn("adopt under that name", err)

    def test_adopt_missing_agent_dies(self):
        code, _, err = self.adopt(["ghost"])
        self.assertEqual(code, 1)
        self.assertIn("no live agent named ghost", err)

    def test_adopt_kind_mismatch_dies(self):
        self.live("helper", kind="pi")
        code, _, err = self.adopt(["helper", "--kind", "muse"])
        self.assertEqual(code, 1)
        self.assertIn("runs kind pi", err)

    def test_adopt_foreign_cwd_dies(self):
        self.live("helper", cwd="/elsewhere")
        code, _, err = self.adopt(["helper"])
        self.assertEqual(code, 1)
        self.assertIn("does not match this project", err)

    def test_adopt_recorded_lane_dies(self):
        self.live("helper")
        code, _, err = self.adopt(["helper"])
        self.assertEqual(code, 0, err)
        code, _, err = self.adopt(["helper"])
        self.assertEqual(code, 1)
        self.assertIn("already recorded", err)

    def test_close_refuses_adopted_tab(self):
        self.live("helper")
        code, _, err = self.adopt(["helper"])
        self.assertEqual(code, 0, err)
        out, cerr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(cerr):
            try:
                self.herd.cmd_close(["helper"])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, 1)
        self.assertIn("not created by herd", cerr.getvalue())
