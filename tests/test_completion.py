#!/usr/bin/env python3
"""Shell completion stays in sync with bin/herd by construction.

The verb list is asserted against the imported herd module's CMDS keys
(importing bin/herd is side-effect-free: its main dispatch sits under
`if __name__ == "__main__"`), and shell-level probes source
contrib/herd-completion.bash with a stubbed `herd` to check kinds, lanes,
and flag behavior end to end.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pretrust import HERD_PATH, ROOT, load_herd

COMPLETION = ROOT / "contrib" / "herd-completion.bash"


def bash_probe(snippet, env=None):
    """Source the completion script, run snippet, print one reply per line."""
    merged = dict(os.environ)
    if env:
        merged.update(env)
    script = f'source "{COMPLETION}"\n{snippet}'
    return subprocess.run(["bash", "-c", script], capture_output=True,
                          text=True, env=merged, check=True).stdout


def complete(words, cword, prelude="", env=None):
    """Drive _herd as bash would: COMPREPLY entries, one per line."""
    assign = " ".join(f'"{w}"' for w in words)
    out = bash_probe(
        f"{prelude}\nCOMP_WORDS=({assign}); COMP_CWORD={cword}; "
        "_herd; printf '%s\\n' \"${COMPREPLY[@]}\"",
        env=env)
    return [line for line in out.splitlines() if line]


class CompletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cmds = sorted(load_herd().CMDS.keys())

    def verbs_from_script(self):
        env = {"HERD_COMPLETION_HERD": str(HERD_PATH)}
        out = bash_probe("_herd_verbs", env=env)
        return sorted(line for line in out.splitlines() if line)

    def test_verbs_match_cmds_exactly(self):
        self.assertEqual(self.verbs_from_script(), self.cmds)

    def test_verbs_complete_first_word(self):
        got = complete(["herd", "s"], 1,
                       env={"HERD_COMPLETION_HERD": str(HERD_PATH)})
        self.assertEqual(sorted(got),
                         [v for v in self.cmds if v.startswith("s")])

    def test_kind_values(self):
        got = complete(["herd", "spawn", "x", "--kind", ""], 4,
                       env={"HERD_COMPLETION_HERD": str(HERD_PATH)})
        self.assertEqual(sorted(got), ["claude", "codex", "muse", "pi"])

    def test_model_takes_no_completion(self):
        got = complete(["herd", "spawn", "x", "--model", ""], 4,
                       env={"HERD_COMPLETION_HERD": str(HERD_PATH)})
        self.assertEqual(got, [])

    def test_profile_session_are_plain_flags(self):
        cases = (("spawn", "--profile"), ("ops", "--session"))
        for verb, flag in cases:
            got = complete(["herd", verb, "x", "--"], 3,
                           env={"HERD_COMPLETION_HERD": str(HERD_PATH)})
            self.assertIn(flag, got)
            val = complete(["herd", verb, "x", flag, ""], 4,
                           env={"HERD_COMPLETION_HERD": str(HERD_PATH)})
            self.assertEqual(val, [])

    def test_lanes_from_status_plus_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            herd_dir = Path(tmp) / ".herd"
            herd_dir.mkdir()
            (herd_dir / "ledger.json").write_text(json.dumps(
                {"ship_mode": "scratch",
                 "lanes": {"impl-x": {"kind": "muse"},
                           "dead-lane": {"kind": "pi"}}}))
            stub = (
                "herd() { if [ \"$1\" = status ]; then printf '%s\\n' "
                "'ship_mode: scratch' "
                "'impl-x           muse    active         live  ready    task: -' "
                "'lonely           pi      -       stray    pane: 7' "
                "'strays (herd adopt <name> to record; close the tab by hand):'; "
                "fi; }"
            )
            got = complete(["herd", "send", ""], 2, prelude=stub,
                           env={"HERD_PROJECT": tmp, "PATH": "/usr/bin:/bin"})
            self.assertEqual(sorted(got), ["dead-lane", "impl-x", "lonely"])


if __name__ == "__main__":
    unittest.main()
