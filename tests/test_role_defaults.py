#!/usr/bin/env python3
"""Per-role project model/effort defaults (impl-*/frontend-* implementer,
review-* reviewer) via ledger keys impl_model/review_model/impl_effort/
review_effort. Mirrors tests/test_glm_defaults.py: storage + validation,
spawn cascades per backend, reclaim precedence, ops ignoring role keys,
and doctor surfacing. Model ids are opaque test strings.
"""
import contextlib
import io
import json
from pathlib import Path
from unittest import mock

from test_worktree_profile_and_land import HerdBase

IMPL = "prov/impl-model"
REVIEW = "prov/review-model"
EXPLICIT = "prov/explicit-model"
REMEMBERED = "prov/remembered-model"
PROJECT = "prov/project-model"
MACHINE = "prov/machine-model"
# Every candidate's banner tokens, so verify_model_banner resolves.
BANNER = ("prov impl-model review-model explicit-model remembered-model "
          "project-model machine-model muse-model spark contributor ready")


class RoleDefaultsBase(HerdBase):
    def setUp(self):
        super().setUp()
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

    def spawn(self, argv):
        return self.run_cmd(self.herd.cmd_spawn, argv)

    def ops(self, argv):
        return self.run_cmd(self.herd.cmd_ops, argv)

    def start_call(self):
        return next(c for c in reversed(self.calls)
                    if c[:2] == ("agent", "start"))

    def role_ledger(self, **extra):
        led = {"ship_mode": "scratch", "lanes": {},
               "impl_model": IMPL, "review_model": REVIEW,
               "impl_effort": "max", "review_effort": "low"}
        led.update(extra)
        self.write_ledger(led)

    def reclaim_ledger(self, lane, **lane_extra):
        rec = {"kind": "muse", "pane": "p9", "tab": "t9",
               "cwd": str(self.repo), "state": "queued",
               "ours": True, "model": REMEMBERED, "effort": "medium",
               "extra": []}
        rec.update(lane_extra)
        self.role_ledger(lanes={lane: rec})
        self.tabs = [{"tab_id": "t9", "label": lane, "number": 3}]
        self.panes = [{"pane_id": "p9", "tab_id": "t9",
                       "cwd": str(self.repo)}]


class RoleSetSurface(RoleDefaultsBase):
    def test_set_get_storage_for_all_four_keys(self):
        self.write_ledger({"ship_mode": "merge",
                           "lanes": {"a": {"state": "queued"}}})
        for key, value in (("impl_model", IMPL), ("review_model", REVIEW),
                           ("impl_effort", "max"), ("review_effort", "low")):
            code, out, err = self.run_cmd(self.herd.cmd_set, [key, value])
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out)["ok"])
        led = self.read_ledger()
        self.assertEqual(led["impl_model"], IMPL)
        self.assertEqual(led["review_model"], REVIEW)
        self.assertEqual(led["impl_effort"], "max")
        self.assertEqual(led["review_effort"], "low")
        self.assertEqual(led["ship_mode"], "merge")
        self.assertEqual(led["lanes"], {"a": {"state": "queued"}})

    def test_set_without_value_dies_for_all_four_keys(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        for key in ("impl_model", "review_model",
                    "impl_effort", "review_effort"):
            for argv in ([key], [key, ""]):
                code, _, err = self.run_cmd(self.herd.cmd_set, argv)
                self.assertEqual(code, 1, argv)
                self.assertIn(f"{key} requires a value", err)

    def test_set_blank_dash_and_trailing_junk_die(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        for key in ("impl_model", "review_model",
                    "impl_effort", "review_effort"):
            for bad in ("--bogus", " ", "   "):
                code, _, err = self.run_cmd(self.herd.cmd_set, [key, bad])
                self.assertEqual(code, 1, (key, bad))
                self.assertIn(f"{key} requires a value", err)
                self.assertNotIn("Traceback", err)
            code, _, err = self.run_cmd(self.herd.cmd_set, [key, "x", "junk"])
            self.assertEqual(code, 1, key)
            self.assertIn("usage", err)
        led = self.read_ledger()
        for key in ("impl_model", "review_model",
                    "impl_effort", "review_effort"):
            self.assertNotIn(key, led)


class MuseRoleCascade(RoleDefaultsBase):
    def test_muse_impl_lane_gets_impl_model_and_effort(self):
        self.role_ledger(muse_model=PROJECT)
        code, out, err = self.spawn(["impl-owner-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], IMPL)
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "max")
        result = json.loads(out)
        self.assertEqual(result["model"], IMPL)
        self.assertTrue(result["model_verified"])
        rec = self.read_ledger()["lanes"]["impl-owner-a"]
        self.assertEqual(rec["model"], IMPL)
        self.assertEqual(rec["effort"], "max")

    def test_muse_review_lane_gets_review_pair(self):
        self.role_ledger()
        code, out, err = self.spawn(["review-ui", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], REVIEW)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertEqual(self.read_ledger()["lanes"]["review-ui"]["model"],
                         REVIEW)

    def test_muse_frontend_lane_gets_impl_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(["frontend-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], IMPL)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "max")

    def test_muse_unroled_lane_falls_back_to_muse_model(self):
        self.role_ledger(muse_model=PROJECT)
        code, out, err = self.spawn(["scout-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "high")
        self.assertEqual(json.loads(out)["model"], PROJECT)

    def test_muse_impl_peer_sub_lane_gets_impl_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(["impl-peer-x", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], IMPL)

    def test_explicit_flags_beat_role(self):
        self.role_ledger()
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--model", EXPLICIT,
             "--reasoning-effort", "medium"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "medium")
        self.assertEqual(json.loads(out)["model"], EXPLICIT)

    def test_reclaim_recorded_beats_role(self):
        self.reclaim_ledger("impl-a")
        code, out, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out).get("reclaimed"))
        call = self.start_call()
        self.assertIn(REMEMBERED, call)
        self.assertNotIn(IMPL, call)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "medium")
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], REMEMBERED)
        self.assertEqual(rec["effort"], "medium")

    def test_role_model_nonstring_falls_through(self):
        self.role_ledger(impl_model=123, muse_model=PROJECT)
        code, _, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertNotIn(123, call)


class PiRoleCascade(RoleDefaultsBase):
    def test_pi_impl_lane_gets_role_model_and_thinking(self):
        self.role_ledger()
        code, out, err = self.spawn(["impl-a", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], IMPL)
        self.assertEqual(call.count("--thinking"), 1)
        self.assertEqual(call[call.index("--thinking") + 1], "max")
        self.assertTrue(json.loads(out)["model_verified"])
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], IMPL)
        self.assertEqual(rec["effort"], "max")

    def test_pi_review_lane_gets_review_pair(self):
        self.role_ledger(pi_model=PROJECT)
        code, _, err = self.spawn(["review-a", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], REVIEW)
        self.assertEqual(call[call.index("--thinking") + 1], "low")

    def test_pi_role_beats_project_and_machine(self):
        code, out, err = self.run_cmd(
            self.herd.cmd_config, ["set", "pi_model", MACHINE])
        self.assertEqual(code, 0, err)
        self.role_ledger(pi_model=PROJECT)
        code, _, err = self.spawn(["frontend-a", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], IMPL)
        self.assertNotIn(PROJECT, call)
        self.assertNotIn(MACHINE, call)

    def test_pi_explicit_beats_role(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "pi", "--model", EXPLICIT,
             "--thinking", "minimal"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(call.count("--thinking"), 1)
        self.assertEqual(call[call.index("--thinking") + 1], "minimal")

    def test_pi_reclaim_recorded_beats_role(self):
        self.reclaim_ledger("impl-a", kind="pi")
        code, out, err = self.spawn(["impl-a", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out).get("reclaimed"))
        call = self.start_call()
        self.assertIn(REMEMBERED, call)
        self.assertNotIn(IMPL, call)
        self.assertEqual(call[call.index("--thinking") + 1], "medium")


class ClaudeCodexRoleCascade(RoleDefaultsBase):
    def test_claude_impl_role_replaces_baked_pair(self):
        self.role_ledger()
        code, out, err = self.spawn(["impl-a", "--kind", "claude"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], IMPL)
        self.assertNotIn("claude-fable-5", call)
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "max")
        self.assertEqual(json.loads(out)["model"], IMPL)

    def test_codex_review_role_replaces_baked_pair(self):
        self.role_ledger()
        code, out, err = self.spawn(["review-a", "--kind", "codex"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("-m"), 1)
        self.assertEqual(call[call.index("-m") + 1], REVIEW)
        self.assertNotIn("gpt-6-astra", call)
        effort_pairs = [call[j + 1] for j, a in enumerate(call)
                        if a == "-c" and j + 1 < len(call)
                        and call[j + 1].startswith("model_reasoning_effort=")]
        self.assertEqual(effort_pairs, ['model_reasoning_effort="low"'])
        self.assertEqual(json.loads(out)["model"], REVIEW)


class OpsIgnoresRole(RoleDefaultsBase):
    def test_ops_ignores_role_keys_muse(self):
        self.role_ledger(muse_model=PROJECT)
        code, _, err = self.ops(["--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertNotIn(IMPL, call)
        self.assertNotIn(REVIEW, call)
        self.assertEqual(call[call.index("--reasoning-effort") + 1], "xhigh")
        self.assertNotIn("max", call)
        self.assertNotIn("low", call)

    def test_ops_ignores_role_keys_pi(self):
        self.role_ledger(ops_model=PROJECT)
        code, _, err = self.ops(["--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertNotIn(IMPL, call)
        self.assertNotIn("--thinking", call)


class DoctorRoleKeys(RoleDefaultsBase):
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

    def test_doctor_surfaces_role_keys_without_gating_ready(self):
        self.role_ledger()
        code, out, err = self.doctor()
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ready"])
        self.assertTrue(self.check(result, "project_impl_model")["ok"])
        self.assertEqual(
            self.check(result, "project_impl_model")["detail"], IMPL)
        self.assertTrue(self.check(result, "project_review_model")["ok"])
        self.assertTrue(self.check(result, "project_impl_effort")["ok"])
        self.assertTrue(self.check(result, "project_review_effort")["ok"])

    def test_doctor_without_role_keys_still_ready(self):
        self.write_ledger({"ship_mode": "scratch", "lanes": {}})
        code, out, err = self.doctor()
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ready"])
        for name in ("project_impl_model", "project_review_model",
                     "project_impl_effort", "project_review_effort"):
            self.assertFalse(self.check(result, name)["ok"], name)


# --- Review handback regressions (findings-review-roles-1) ---


class LaneRoleEdges(RoleDefaultsBase):
    def test_lane_role_prefix_edges(self):
        cases = [("impl-a", "impl"), ("impl-owner-x", "impl"),
                 ("impl-peer-x", "impl"), ("frontend-a", "impl"),
                 ("review-a", "review"), ("review-ui", "review"),
                 ("impl", None), ("review", None), ("frontend", None),
                 ("ximpl-a", None), ("my-review-a", None),
                 ("scout-a", None), ("", None)]
        for name, want in cases:
            self.assertEqual(self.herd.lane_role(name), want, name)


class FreshExtrasCollapse(RoleDefaultsBase):
    """Extras model/effort on a fresh spawn collapse baked + extras
    alias pairs to exactly one native pair (never duplicated)."""

    def test_muse_fresh_extras_effort_single_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--reasoning-effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertNotIn("high", call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")

    def test_muse_fresh_extras_effort_alias_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertEqual(call.count("--effort"), 0)

    def test_claude_fresh_extras_effort_single_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "claude", "--", "--effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "low")
        self.assertNotIn("high", call)

    def test_codex_fresh_extras_effort_single_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--", "-c",
             'model_reasoning_effort="low"'])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        pairs = [call[j + 1] for j, a in enumerate(call)
                 if a == "-c" and j + 1 < len(call)
                 and call[j + 1].startswith("model_reasoning_effort=")]
        self.assertEqual(pairs, ['model_reasoning_effort="low"'])

    def test_codex_fresh_extras_config_long_form_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--", "--config",
             'model_reasoning_effort="low"'])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--config"), 0)
        pairs = [call[j + 1] for j, a in enumerate(call)
                 if a == "-c" and j + 1 < len(call)
                 and call[j + 1].startswith("model_reasoning_effort=")]
        self.assertEqual(pairs, ['model_reasoning_effort="low"'])

    def test_pi_fresh_extras_thinking_single_pair(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", "--thinking", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--thinking"), 1)
        self.assertEqual(call[call.index("--thinking") + 1], "low")

    def test_muse_fresh_extras_model_single_pair(self):
        self.role_ledger(muse_model=PROJECT)
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)

    def test_muse_fresh_extras_dash_m_alias_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "-m", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(call.count("-m"), 0)

    def test_codex_fresh_extras_model_alias_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("-m"), 1)
        self.assertEqual(call[call.index("-m") + 1], EXPLICIT)
        self.assertEqual(call.count("--model"), 0)

    def test_claude_fresh_extras_dash_m_alias_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "claude", "--", "-m", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(call.count("-m"), 0)

    def test_pi_fresh_extras_model_single_pair(self):
        self.role_ledger(pi_model=PROJECT)
        code, _, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)


class ReclaimExtrasPrecedence(RoleDefaultsBase):
    """New extras beat the reclaim-recorded model/effort (current
    argv wins outright), collapsing to one native pair per kind."""

    def test_muse_reclaim_new_extras_model_wins(self):
        self.reclaim_ledger("impl-a")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out).get("reclaimed"))
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertNotIn(REMEMBERED, call)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "medium")
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], EXPLICIT)
        self.assertEqual(rec["effort"], "medium")

    def test_pi_reclaim_new_extras_model_wins_single(self):
        self.reclaim_ledger("impl-a", kind="pi")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", "--model", EXPLICIT])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out).get("reclaimed"))
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertNotIn(REMEMBERED, call)
        self.assertEqual(call[call.index("--thinking") + 1], "medium")
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)

    def test_muse_reclaim_new_extras_effort_wins_single(self):
        self.reclaim_ledger("impl-a")
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--reasoning-effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertIn(REMEMBERED, call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")

    def test_claude_reclaim_new_extras_effort_wins_single(self):
        self.reclaim_ledger("impl-a", kind="claude")
        code, _, err = self.spawn(
            ["impl-a", "--kind", "claude", "--", "--effort", "low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "low")
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], REMEMBERED)

    def test_codex_reclaim_new_extras_effort_wins_single(self):
        self.reclaim_ledger("impl-a", kind="codex")
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--", "-c",
             'model_reasoning_effort="low"'])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        pairs = [call[j + 1] for j, a in enumerate(call)
                 if a == "-c" and j + 1 < len(call)
                 and call[j + 1].startswith("model_reasoning_effort=")]
        self.assertEqual(pairs, ['model_reasoning_effort="low"'])
        self.assertEqual(call.count("-m"), 1)
        self.assertEqual(call[call.index("-m") + 1], REMEMBERED)


class AdoptExtrasRecording(RoleDefaultsBase):
    def adopt_setup(self, lane, kind):
        live = {lane: {"name": lane, "agent": kind, "pane_id": "p9",
                       "tab_id": "t9", "cwd": str(self.repo)}}
        patcher = mock.patch.object(self.herd, "live_agents",
                                    lambda: live)
        patcher.start()
        self.addCleanup(patcher.stop)
        rec = {"kind": kind, "pane": "p9", "tab": "t9",
               "cwd": str(self.repo), "state": "queued", "ours": True,
               "model": REMEMBERED, "effort": "medium", "extra": []}
        self.role_ledger(lanes={lane: rec})

    def test_adopt_muse_extras_model_and_effort_recorded(self):
        self.adopt_setup("impl-a", "muse")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--model", EXPLICIT,
             "--reasoning-effort", "low"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["adopted"])
        self.assertFalse(any(c[:2] == ("agent", "start")
                             for c in self.calls))
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], EXPLICIT)
        self.assertEqual(rec["effort"], "low")

    def test_adopt_pi_extras_model_and_thinking_recorded(self):
        self.adopt_setup("impl-a", "pi")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", "--model", EXPLICIT,
             "--thinking", "low"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["adopted"])
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], EXPLICIT)
        self.assertEqual(rec["effort"], "low")


class HandEditedSanitize(RoleDefaultsBase):
    def test_dash_leading_role_values_fall_through(self):
        self.role_ledger(impl_model="-evil", impl_effort="-bogus",
                         muse_model=PROJECT)
        code, _, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertNotIn("-evil", call)
        self.assertNotIn("-bogus", call)
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "high")
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], PROJECT)
        self.assertNotIn("effort", rec)

    def test_blank_role_values_fall_through(self):
        self.role_ledger(impl_model="  ", impl_effort=" ",
                         muse_model=PROJECT)
        code, _, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertNotIn(" ", call)
        self.assertEqual(call[call.index("--model") + 1], PROJECT)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "high")


class UnknownKindGating(RoleDefaultsBase):
    def test_unknown_kind_gets_no_role_fill(self):
        self.role_ledger()
        code, _, err = self.spawn(["impl-a", "--kind", "bogus"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertNotIn(IMPL, call)
        self.assertNotIn("--model", call)
        self.assertNotIn("--thinking", call)
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertNotIn("model", rec)
        self.assertNotIn("effort", rec)


# --- Delta-review handback regressions (findings-review-roles-2) ---


class FreshEqualsExtrasCollapse(RoleDefaultsBase):
    """--flag=value extras collapse like space forms: one native
    pair, extras value wins and is recorded."""

    def test_muse_fresh_extras_effort_equals_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--effort=low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertNotIn("--effort=low", call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")

    def test_muse_fresh_extras_model_equals_collapses(self):
        self.role_ledger(muse_model=PROJECT)
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", f"--model={EXPLICIT}"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertNotIn(f"--model={EXPLICIT}", call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)

    def test_muse_fresh_extras_dash_m_equals_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", f"-m={EXPLICIT}"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(call.count("-m"), 0)

    def test_pi_fresh_extras_thinking_equals_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", "--thinking=low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--thinking"), 1)
        self.assertEqual(call[call.index("--thinking") + 1], "low")
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")

    def test_pi_fresh_extras_model_equals_collapses(self):
        self.role_ledger(pi_model=PROJECT)
        code, _, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", f"--model={EXPLICIT}"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)

    def test_claude_fresh_extras_effort_equals_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "claude", "--", "--effort=low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--effort"), 1)
        self.assertEqual(call[call.index("--effort") + 1], "low")
        self.assertNotIn("--effort=low", call)

    def test_codex_fresh_extras_model_equals_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--", f"--model={EXPLICIT}"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("-m"), 1)
        self.assertEqual(call[call.index("-m") + 1], EXPLICIT)
        self.assertFalse(any(a.startswith("--model") for a in call))


class ReclaimEqualsAndRestoredExtras(RoleDefaultsBase):
    def test_muse_reclaim_new_extras_effort_equals_wins(self):
        self.reclaim_ledger("impl-a")
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", "--reasoning-effort=low"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "low")
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")

    def test_muse_reclaim_new_extras_model_equals_wins(self):
        self.reclaim_ledger("impl-a")
        code, _, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", f"--model={EXPLICIT}"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--model"), 1)
        self.assertEqual(call[call.index("--model") + 1], EXPLICIT)
        self.assertNotIn(REMEMBERED, call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["model"],
                         EXPLICIT)

    def test_muse_reclaim_restored_extras_effort_keeps_recorded(self):
        self.reclaim_ledger(
            "impl-a", extra=["--reasoning-effort", "low"])
        code, _, err = self.spawn(["impl-a", "--kind", "muse"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--reasoning-effort"), 1)
        self.assertEqual(
            call[call.index("--reasoning-effort") + 1], "medium")
        self.assertNotIn("low", call)
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["effort"], "medium")
        self.assertEqual(rec["extra"], ["--reasoning-effort", "low"])

    def test_pi_reclaim_restored_extras_thinking_keeps_recorded(self):
        self.reclaim_ledger("impl-a", kind="pi",
                            extra=["--thinking", "low"])
        code, _, err = self.spawn(["impl-a", "--kind", "pi"])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        self.assertEqual(call.count("--thinking"), 1)
        self.assertEqual(call[call.index("--thinking") + 1], "medium")
        self.assertNotIn("low", call)
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "medium")


class AdoptEqualsExtrasRecording(RoleDefaultsBase):
    def adopt_setup(self, lane, kind):
        live = {lane: {"name": lane, "agent": kind, "pane_id": "p9",
                       "tab_id": "t9", "cwd": str(self.repo)}}
        patcher = mock.patch.object(self.herd, "live_agents",
                                    lambda: live)
        patcher.start()
        self.addCleanup(patcher.stop)
        rec = {"kind": kind, "pane": "p9", "tab": "t9",
               "cwd": str(self.repo), "state": "queued", "ours": True,
               "model": REMEMBERED, "effort": "medium", "extra": []}
        self.role_ledger(lanes={lane: rec})

    def test_adopt_muse_equals_extras_recorded(self):
        self.adopt_setup("impl-a", "muse")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "muse", "--", f"--model={EXPLICIT}",
             "--effort=low"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["adopted"])
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], EXPLICIT)
        self.assertEqual(rec["effort"], "low")

    def test_adopt_pi_equals_extras_recorded(self):
        self.adopt_setup("impl-a", "pi")
        code, out, err = self.spawn(
            ["impl-a", "--kind", "pi", "--", f"--model={EXPLICIT}",
             "--thinking=low"])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["adopted"])
        rec = self.read_ledger()["lanes"]["impl-a"]
        self.assertEqual(rec["model"], EXPLICIT)
        self.assertEqual(rec["effort"], "low")


class CodexBarePairExtras(RoleDefaultsBase):
    def test_codex_fresh_bare_pair_arg_collapses(self):
        self.role_ledger()
        code, _, err = self.spawn(
            ["impl-a", "--kind", "codex", "--",
             'model_reasoning_effort="low"'])
        self.assertEqual(code, 0, err)
        call = self.start_call()
        # Exactly one occurrence, as the -c pair value — no stray
        # bare positional riding next to the appended pair.
        self.assertEqual(call.count('model_reasoning_effort="low"'), 1)
        idx = call.index('model_reasoning_effort="low"')
        self.assertEqual(call[idx - 1], "-c")
        self.assertEqual(self.read_ledger()["lanes"]["impl-a"]["effort"],
                         "low")


if __name__ == "__main__":
    import unittest
    unittest.main()
