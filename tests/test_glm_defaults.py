#!/usr/bin/env python3
"""Machine-wide + per-project pi model defaults (GLM via pi).

Machine defaults live in one JSON file resolved at call time from
$XDG_CONFIG_HOME/herd/config.json or ~/.config/herd/config.json
(keys ops_model, pi_model); project overrides are ledger top-level
keys via `herd set`. Model ids here are opaque test strings — no real
provider id is pinned (pi is not installed on the test machine).
"""
import contextlib
import io
import json
import os
import stat
from pathlib import Path
from unittest import mock

from test_worktree_profile_and_land import HerdBase

# Distinct tokens per candidate so the advisory banner check resolves
# for exactly the model under test (see verify_model_banner).
MACHINE = "prov/machine-model"
PROJECT = "prov/project-model"
EXPLICIT = "prov/explicit-model"
REMEMBERED = "prov/remembered-model"
BANNER = "machine-model project-model explicit-model remembered-model ready"


class GlmDefaultsBase(HerdBase):
    def setUp(self):
        super().setUp()
        # Machine config resolves from the environment at call time:
        # drop XDG so the per-test HOME (patched by HerdBase) governs,
        # unless a test sets XDG explicitly.
        sentinel = object()
        saved = os.environ.pop("XDG_CONFIG_HOME", sentinel)
        if saved is not sentinel:
            self.addCleanup(os.environ.__setitem__, "XDG_CONFIG_HOME", saved)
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
            return 0, {}

        for name, replacement in [
            ("herdr", fake_herdr),
            ("live_agents", lambda: {}),
            ("pretrust", lambda *_: None),
            ("read_pane", lambda *_a, **_k: BANNER),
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

    def config(self, argv):
        return self.run_cmd(self.herd.cmd_config, argv)

    def set_machine(self, key, value):
        code, out, err = self.config(["set", key, value])
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def start_call(self):
        return next(c for c in reversed(self.calls)
                    if c[:2] == ("agent", "start"))

    def spawn(self, argv):
        return self.run_cmd(self.herd.cmd_spawn, argv)

    def ops(self, argv):
        return self.run_cmd(self.herd.cmd_ops, argv)

    def machine_path(self):
        return Path(self.herd.machine_config_path())


class MachineConfigSurface(GlmDefaultsBase):
    def test_set_get_round_trip(self):
        result = self.set_machine("pi_model", MACHINE)
        self.assertEqual(result["value"], MACHINE)
        code, out, err = self.config(["get", "pi_model"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["value"], MACHINE)
        # The other key is untouched (null, not an error).
        code, out, _ = self.config(["get", "ops_model"])
        self.assertEqual(code, 0)
        self.assertIsNone(json.loads(out)["value"])
        # Persisted under ~/.config/herd/config.json (HOME is per-test).
        path = Path(os.environ["HOME"]) / ".config" / "herd" / "config.json"
        self.assertEqual(self.machine_path(), path)
        self.assertEqual(json.loads(path.read_text())["pi_model"], MACHINE)

    def test_write_is_owner_only(self):
        self.set_machine("ops_model", MACHINE)
        mode = stat.S_IMODE(self.machine_path().stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_set_without_value_dies(self):
        for argv in (["set", "pi_model"], ["set", "ops_model", ""],
                     ["set", "pi_model", ""]):
            code, _, err = self.config(argv)
            self.assertEqual(code, 1, argv)
            self.assertIn("requires a value", err)

    def test_usage_errors_die_with_usage(self):
        for argv in ([], ["--bogus"], ["bogus"], ["set"], ["get"],
                     ["set", "bogus_key", "x"], ["get", "bogus_key"],
                     ["get", "pi_model", "extra"]):
            code, _, err = self.config(argv)
            self.assertEqual(code, 1, argv)
            self.assertIn("usage", err, argv)
            self.assertNotIn("Traceback", err)

    def test_xdg_config_home_governs_path(self):
        xdg = Path(self.tmp.name) / "xdg"
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg)}):
            self.set_machine("ops_model", MACHINE)
            expect = xdg / "herd" / "config.json"
            self.assertEqual(json.loads(expect.read_text())["ops_model"],
                             MACHINE)
            code, out, _ = self.config(["get", "ops_model"])
            self.assertEqual(json.loads(out)["value"], MACHINE)

    def test_corrupt_config_reads_as_empty(self):
        path = self.machine_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json")
        self.assertEqual(self.herd.load_machine_config(), {})
        self.assertIsNone(self.herd.machine_model("pi_model"))
        code, out, err = self.config(["get", "pi_model"])
        self.assertEqual(code, 0, err)
        self.assertIsNone(json.loads(out)["value"])

    def test_non_dict_config_reads_as_empty(self):
        path = self.machine_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('["pi_model"]')
        self.assertEqual(self.herd.load_machine_config(), {})


class ProjectSetSurface(GlmDefaultsBase):
    def test_set_pi_and_ops_model_store_ledger_keys(self):
        self.write_ledger({"ship_mode": "merge",
                           "lanes": {"a": {"state": "queued"}}})
        for key, value in (("pi_model", PROJECT), ("ops_model", MACHINE)):
            code, out, err = self.run_cmd(self.herd.cmd_set, [key, value])
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out)["ok"])
        led = self.read_ledger()
        self.assertEqual(led["pi_model"], PROJECT)
        self.assertEqual(led["ops_model"], MACHINE)
        self.assertEqual(led["ship_mode"], "merge")
        self.assertEqual(led["lanes"], {"a": {"state": "queued"}})

    def test_set_pi_ops_model_without_value_dies(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        for key in ("pi_model", "ops_model"):
            for argv in ([key], [key, ""]):
                code, _, err = self.run_cmd(self.herd.cmd_set, argv)
                self.assertEqual(code, 1, argv)
                self.assertIn(f"{key} requires a value", err)


class PiSpawnCascade(GlmDefaultsBase):
    def test_spawn_uses_machine_default(self):
        self.set_machine("pi_model", MACHINE)
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], MACHINE)
        result = json.loads(out)
        self.assertEqual(result["model"], MACHINE)
        self.assertTrue(result["model_verified"])
        self.assertEqual(self.read_ledger()["lanes"]["lane"]["model"],
                         MACHINE)

    def test_spawn_project_beats_machine(self):
        self.set_machine("pi_model", MACHINE)
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "pi_model": PROJECT})
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertNotIn(MACHINE, call)
        self.assertEqual(json.loads(out)["model"], PROJECT)

    def test_spawn_explicit_beats_project_and_machine(self):
        self.set_machine("pi_model", MACHINE)
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "pi_model": PROJECT})
        code, out, err = self.spawn(
            ["lane", "--kind", "pi", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(json.loads(out)["model"], EXPLICIT)

    def test_spawn_no_defaults_keeps_todays_behavior(self):
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertNotIn("--model", call)
        result = json.loads(out)
        self.assertNotIn("model", result)
        self.assertNotIn("model", self.read_ledger()["lanes"]["lane"])

    def test_spawn_corrupt_machine_config_falls_back_silently(self):
        path = self.machine_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{corrupt")
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("--model", self.start_call())

    def test_reclaim_recorded_model_beats_project_and_machine(self):
        self.set_machine("pi_model", MACHINE)
        self.write_ledger({
            "ship_mode": "scratch", "pi_model": PROJECT,
            "lanes": {"lane": {"kind": "pi", "pane": "p9", "tab": "t9",
                               "cwd": str(self.repo), "state": "queued",
                               "ours": True, "model": REMEMBERED,
                               "extra": []}}})
        self.tabs = [{"tab_id": "t9", "label": "lane", "number": 3}]
        self.panes = [{"pane_id": "p9", "tab_id": "t9",
                       "cwd": str(self.repo)}]
        code, out, err = self.spawn(["lane", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result.get("reclaimed"))
        call = self.start_call()
        self.assertIn(REMEMBERED, call)
        self.assertNotIn(PROJECT, call)
        self.assertNotIn(MACHINE, call)
        self.assertEqual(self.read_ledger()["lanes"]["lane"]["model"],
                         REMEMBERED)


class PiOpsCascade(GlmDefaultsBase):
    def test_ops_uses_machine_ops_model(self):
        self.set_machine("ops_model", MACHINE)
        code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], MACHINE)
        self.assertTrue(json.loads(out)["model_verified"])

    def test_ops_project_beats_machine(self):
        self.set_machine("ops_model", MACHINE)
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "ops_model": PROJECT})
        code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertNotIn(MACHINE, call)

    def test_ops_explicit_beats_project_and_machine(self):
        self.set_machine("ops_model", MACHINE)
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "ops_model": PROJECT})
        code, out, err = self.ops(["--kind", "pi", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)

    def test_ops_machine_beats_remembered(self):
        self.set_machine("ops_model", MACHINE)
        self.herd.save_ops_memory(self.herd.ops_agent_name(), {
            "kind": "pi", "model": REMEMBERED, "effort": None,
            "effort_explicit": False, "extra": []})
        code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], MACHINE)
        self.assertNotIn(REMEMBERED, call)

    def test_ops_remembered_fills_gap_without_defaults(self):
        self.herd.save_ops_memory(self.herd.ops_agent_name(), {
            "kind": "pi", "model": REMEMBERED, "effort": None,
            "effort_explicit": False, "extra": []})
        code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertIn(REMEMBERED, call)

    def test_ops_corrupt_machine_config_falls_back_silently(self):
        path = self.machine_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{corrupt")
        code, out, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("--model", self.start_call())


class DoctorDefaults(GlmDefaultsBase):
    def doctor(self):
        self.which = {"herdr": "/bin/herdr", "muse": "/bin/muse",
                      "pi": "/bin/pi", "claude": None, "codex": None}
        patches = [
            mock.patch.object(self.herd, "server_up", lambda: True),
            mock.patch.object(
                self.herd, "shutil",
                mock.Mock(**{"which.side_effect":
                             lambda b: self.which.get(b)})),
            mock.patch.object(self.herd, "ops_skill_dir",
                              lambda: "/skills/herdr-fleet"),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        return self.run_cmd(self.herd.cmd_doctor, [])

    def check(self, result, name):
        return next(c for c in result["checks"] if c["name"] == name)

    def test_doctor_surfaces_machine_and_project_defaults(self):
        self.set_machine("pi_model", MACHINE)
        self.write_ledger({"ship_mode": "scratch", "lanes": {},
                           "ops_model": PROJECT})
        code, out, err = self.doctor()
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ready"])  # informational: ready unchanged
        self.assertTrue(self.check(result, "machine_pi_model")["ok"])
        self.assertEqual(self.check(result, "machine_pi_model")["detail"],
                         MACHINE)
        self.assertFalse(self.check(result, "machine_ops_model")["ok"])
        self.assertTrue(self.check(result, "project_ops_model")["ok"])
        self.assertFalse(self.check(result, "project_pi_model")["ok"])

    def test_doctor_without_defaults_still_ready(self):
        code, out, err = self.doctor()
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ready"])
        for name in ("machine_pi_model", "machine_ops_model",
                     "project_pi_model", "project_ops_model"):
            self.assertFalse(self.check(result, name)["ok"], name)


if __name__ == "__main__":
    import unittest
    unittest.main()
