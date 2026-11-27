#!/usr/bin/env python3
"""Versioned installs: --version parsing, VERSION derivation, herd version.

Covers the release/rollback contract in docs/releases.md:
1. `--version` accepts both `--version TAG` and `--version=TAG`; a bare
   `--version` dies with a usage error.
2. Unknown versions are refused with the available list (never silently
   installed); the default stays `main` (no pinning, no checkout).
3. `write_version_file` derives tag-on-exact-match else commit sha else
   `unknown` into exactly one file, never hand-edited per release.
4. `herd version` prints the installed version from that file, falling
   back to git, then `unknown`.
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_pretrust import load_herd

REPO = Path(__file__).resolve().parent.parent
BOOTSTRAP = REPO / "bootstrap.sh"
HERD = REPO / "bin" / "herd"


def run_bootstrap(*args, env_extra=None):
    env = dict(os.environ, HERD_FLEET_NO_FETCH="1")
    if env_extra:
        env.update(env_extra)
    return subprocess.run([str(BOOTSTRAP), *args],
                          capture_output=True, text=True, env=env)


def source_run(cmds, repo_dir=None, skill_dir=None):
    """Run shell `cmds` with bootstrap.sh functions loaded (no install)."""
    env = dict(os.environ, HERD_FLEET_SOURCE_ONLY="1",
               HERD_FLEET_NO_FETCH="1")
    prefix = ""
    if repo_dir is not None:
        prefix += f'REPO_DIR="{repo_dir}"; '
    if skill_dir is not None:
        prefix += f'SKILL_DIR="{skill_dir}"; '
    script = f'source "{BOOTSTRAP}"; set +e; {prefix}{cmds}'
    return subprocess.run(["bash", "-c", script],
                          capture_output=True, text=True, env=env)


def make_version_repo(path, tag=None):
    """A temp git repo on main with one commit, optionally tagged."""
    path.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "init", "-b", "main", str(path)],
                   capture_output=True, check=True, env=env)
    (path / "seed.txt").write_text("seed\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"],
                   capture_output=True, check=True, env=env)
    subprocess.run(["git", "-C", str(path), "commit", "-m", "seed"],
                   capture_output=True, check=True, env=env)
    if tag:
        subprocess.run(["git", "-C", str(path), "tag", tag],
                       capture_output=True, check=True, env=env)
    return path


class VersionFlagParsing(unittest.TestCase):
    def test_help_mentions_version(self):
        r = run_bootstrap("--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--version", r.stdout)

    def test_space_form_reaches_version_check(self):
        r = run_bootstrap("--version", "v9.9.9-nope", "--orchestrator", "muse")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown version 'v9.9.9-nope'", r.stderr)

    def test_equals_form_reaches_version_check(self):
        r = run_bootstrap("--version=v9.9.9-nope", "--orchestrator", "muse")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown version 'v9.9.9-nope'", r.stderr)

    def test_bare_version_requires_value(self):
        r = run_bootstrap("--version")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--version requires a value", r.stderr)

    def test_empty_equals_version_requires_value(self):
        r = run_bootstrap("--version=")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--version requires a value", r.stderr)

    def test_unknown_version_refuses_with_available_list(self):
        r = run_bootstrap("--version", "v9.9.9-nope", "--orchestrator", "muse")
        self.assertNotEqual(r.returncode, 0)
        output = r.stdout + r.stderr
        self.assertIn("available versions", output)

    def test_default_stays_main_without_flag(self):
        # No --version: usage/help path never mentions pinning refusal;
        # the parsing default is main, which skips the checkout entirely.
        # Proved directly: sourcing shows VERSION_WANT defaults to main.
        r = source_run('echo "want=$VERSION_WANT"')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("want=main", r.stdout)


class PinAndDerive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_pin_checks_out_tag(self):
        repo = make_version_repo(self.root / "repo", tag="v0.0.9")
        head_before = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        (repo / "second.txt").write_text("second\n")
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "-C", str(repo), "add", "-A"],
                       capture_output=True, check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "second"],
                       capture_output=True, check=True, env=env)
        r = source_run("pin_version v0.0.9", repo_dir=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        head_after = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(head_after, head_before)

    def test_pin_unknown_tag_refuses_with_list(self):
        repo = make_version_repo(self.root / "repo", tag="v0.0.9")
        r = source_run("pin_version v9.9.9-nope", repo_dir=repo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown version 'v9.9.9-nope'", r.stderr)
        self.assertIn("v0.0.9", r.stderr)

    def test_pin_main_returns_to_branch(self):
        repo = make_version_repo(self.root / "repo", tag="v0.0.9")
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", "tags/v0.0.9"],
                       capture_output=True, check=True)
        r = source_run("pin_version main", repo_dir=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        branch = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(branch, "main")

    def test_pin_main_from_tag_clone_without_local_main(self):
        # Fresh `clone --branch vX.Y.Z`: HEAD detached, no local
        # refs/heads/main — only origin/main. The old pre-check refused
        # this state; plain checkout DWIMs the tracking branch instead.
        origin = make_version_repo(self.root / "origin", tag="v0.0.9")
        clone = self.root / "clone"
        subprocess.run(
            ["git", "clone", "-q", "--branch", "v0.0.9",
             str(origin), str(clone)],
            capture_output=True, check=True)
        local_main = subprocess.run(
            ["git", "-C", str(clone), "rev-parse", "--verify", "--quiet",
             "refs/heads/main"],
            capture_output=True)
        self.assertNotEqual(local_main.returncode, 0)
        r = source_run("pin_version main", repo_dir=clone)
        self.assertEqual(r.returncode, 0, r.stderr)
        branch = subprocess.run(
            ["git", "-C", str(clone), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(branch, "main")

    def test_pin_main_fails_with_versions_list_when_nowhere(self):
        repo = make_version_repo(self.root / "repo")
        subprocess.run(["git", "-C", str(repo), "branch", "-m", "other"],
                       capture_output=True, check=True)
        r = source_run("pin_version main", repo_dir=repo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not check out 'main'", r.stderr)
        self.assertIn("available versions", r.stderr)

    def test_list_versions_names_tags(self):
        repo = make_version_repo(self.root / "repo", tag="v0.0.9")
        r = source_run("list_versions", repo_dir=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("v0.0.9", r.stdout)

    def test_derive_tag_on_exact_match(self):
        repo = make_version_repo(self.root / "repo", tag="v0.0.9")
        skill = self.root / "skill"
        skill.mkdir()
        r = source_run("write_version_file", repo_dir=repo, skill_dir=skill)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((skill / "VERSION").read_text(), "v0.0.9\n")

    def test_derive_sha_on_untagged_main(self):
        repo = make_version_repo(self.root / "repo")
        skill = self.root / "skill"
        skill.mkdir()
        r = source_run("write_version_file", repo_dir=repo, skill_dir=skill)
        self.assertEqual(r.returncode, 0, r.stderr)
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                             capture_output=True, text=True,
                             check=True).stdout.strip()
        self.assertEqual((skill / "VERSION").read_text(), sha + "\n")
        self.assertRegex(sha, r"^[0-9a-f]{40}$")

    def test_derive_unknown_outside_git(self):
        skill = self.root / "skill"
        skill.mkdir()
        r = source_run("write_version_file",
                       repo_dir=self.root / "not-a-repo", skill_dir=skill)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((skill / "VERSION").read_text(), "unknown\n")


class HerdVersionVerb(unittest.TestCase):
    def setUp(self):
        self.herd = load_herd()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.herd.cmd_version([])
        return out.getvalue().strip()

    def test_version_file_wins(self):
        skill = Path(self.tmp.name) / "skill"
        skill.mkdir()
        (skill / "VERSION").write_text("v0.1.0\n")
        with mock.patch.object(self.herd, "ops_skill_dir",
                               return_value=str(skill)):
            self.assertEqual(self.run_version(), "v0.1.0")

    def test_missing_file_falls_back_to_git(self):
        with mock.patch.object(self.herd, "ops_skill_dir",
                               return_value=str(REPO / "skills" / "herdr-fleet")):
            ver = self.run_version()
        self.assertRegex(ver, r"^(v\S+|[0-9a-f]{40})$")

    def test_no_skill_dir_prints_unknown(self):
        with mock.patch.object(self.herd, "ops_skill_dir",
                               return_value=None):
            self.assertEqual(self.run_version(), "unknown")

    def test_version_in_argv_usage(self):
        r = subprocess.run([str(HERD)], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("version", r.stderr)

    def test_version_subprocess(self):
        r = subprocess.run([str(HERD), "version"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout.strip(), r"^(v\S+|[0-9a-f]{40}|unknown)$")


if __name__ == "__main__":
    unittest.main()
