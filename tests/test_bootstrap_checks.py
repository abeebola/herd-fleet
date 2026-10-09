"""Focused regression tests for bootstrap.sh checks (herd-fleet local).

Covers real bootstrap failures fixed during development plus the
multi-backend selection surface:
1. `herd` prints usage but exits 2, so a naive `herd | grep` check fails
   under `set -o pipefail` — the `|| true` guard is load-bearing.
2. `muse skills install` refuses a reinstall without `--force`, breaking
   bootstrap idempotency.
3. `--orchestrator` must accept muse|pi and reject anything else.
4. The skill description must fit pi's 1024-char frontmatter cap.
"""
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERD = REPO / "bin" / "herd"
BOOTSTRAP = REPO / "bootstrap.sh"
SKILL = REPO / "skills" / "herdr-fleet" / "SKILL.md"


def run_bash(script):
    return subprocess.run(
        ["bash", "-o", "pipefail", "-c", script],
        capture_output=True, text=True,
    )


def test_herd_usage_check_passes_despite_exit_2():
    # Exact pipeline shape used by bootstrap.sh step 4.
    r = run_bash(f'{{ "{HERD}" 2>&1 || true; }} | grep -q "^usage: herd"')
    assert r.returncode == 0


def test_naive_usage_check_fails_under_pipefail():
    # Documents WHY the guard exists: without `|| true`, herd's exit 2
    # fails the pipeline even though grep matches.
    r = run_bash(f'"{HERD}" 2>&1 | grep -q "^usage: herd"')
    assert r.returncode != 0


def test_skills_install_uses_force_for_idempotency():
    text = BOOTSTRAP.read_text()
    assert "muse skills install" in text and "--force" in text
    # The --force must be on the install line, not somewhere unrelated.
    install_lines = [ln for ln in text.splitlines() if "muse skills install" in ln]
    assert install_lines and all("--force" in ln for ln in install_lines)


def test_bootstrap_bash_syntax():
    r = subprocess.run(["bash", "-n", str(BOOTSTRAP)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_bootstrap_help():
    r = subprocess.run([str(BOOTSTRAP), "--help"], capture_output=True, text=True)
    assert r.returncode == 0
    assert "--orchestrator muse|pi" in r.stdout


def test_bootstrap_rejects_bad_orchestrator():
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "bogus"],
        capture_output=True, text=True,
    )
    assert r.returncode != 0
    assert "must be muse or pi" in r.stderr


def test_bootstrap_rejects_unknown_arg():
    r = subprocess.run(
        [str(BOOTSTRAP), "--bogus"], capture_output=True, text=True,
    )
    assert r.returncode != 0


def test_pi_skill_install_path_present():
    # The pi backend installs via ~/.agents/skills symlink (verified pi
    # discovery location); the script must wire it, not just muse.
    text = BOOTSTRAP.read_text()
    assert ".agents/skills" in text
    assert "muse skills install" in text


def test_skill_description_fits_pi_cap():
    text = SKILL.read_text()
    m = re.search(r'^description:\s*"(.*)"\s*$', text, re.M)
    assert m, "no description frontmatter found"
    assert len(m.group(1)) <= 1024, len(m.group(1))


def test_bootstrap_install_wiring_present():
    # Both backends must be auto-installable; the exact one-liners are
    # the contract (verified against vendor sources). pi installs via
    # npm only: pi.dev/install.sh needs node + a terminal itself and
    # interactively mutates installs outside PATH, so it stays a manual
    # route, never an automatic one.
    text = BOOTSTRAP.read_text()
    assert "https://dev.meta.ai/install.sh" in text
    assert "npm install -g --ignore-scripts @earendil-works/pi-coding-agent" in text
    assert "node 22.19+" in text
    assert "https://pi.dev/install.sh" in text  # manual guidance only
    assert "installing pi via https://pi.dev" not in text
    assert "HERD_FLEET_NO_INSTALL" in text


def test_bootstrap_python_handling_present():
    # herd runs on 3.9+ with degraded codex pretrust below 3.11;
    # --install-python upgrades via brew or uv instead of degrading.
    text = BOOTSTRAP.read_text()
    assert "import tomllib" in text
    assert "--install-python" in text
    assert "brew install python3" in text
    assert "uv python install 3.12" in text
    assert "https://astral.sh/uv/install.sh" in text
    assert "runs degraded" in text


def _old_python_dir():
    # A stub python3 that lacks tomllib, to simulate macOS system 3.9.
    import os
    import stat
    import tempfile
    d = tempfile.mkdtemp(prefix="oldpy")
    p = os.path.join(d, "python3")
    with open(p, "w") as f:
        f.write("#!/bin/sh\nexit 1\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


def test_bootstrap_warns_not_fails_on_old_python():
    # Old python3 + installs forbidden: warn about degradation, then
    # proceed to step 1 (which fails on the hatch — proving the gate
    # did not stop us).
    import os
    env = dict(os.environ, PATH=f"{_old_python_dir()}:/usr/bin:/bin",
               HERD_FLEET_NO_INSTALL="1")
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "muse"],
        capture_output=True, text=True, env=env,
    )
    assert r.returncode != 0
    assert "WARNING" in r.stdout
    assert "runs degraded" in r.stdout
    assert "HERD_FLEET_NO_INSTALL is set" in r.stderr


def test_bootstrap_no_install_wins_over_install_python():
    # The hatch forbids ALL installing, including --install-python.
    import os
    env = dict(os.environ, PATH=f"{_old_python_dir()}:/usr/bin:/bin",
               HERD_FLEET_NO_INSTALL="1")
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "muse", "--install-python"],
        capture_output=True, text=True, env=env,
    )
    assert r.returncode != 0
    assert "installing python" not in r.stdout
    assert "runs degraded" in r.stdout


def test_bootstrap_no_install_hatch_fails_with_guidance():
    # Offline-safe: hide all backends, forbid installing, expect the
    # manual instructions (not a network attempt, not a bare failure).
    import os
    import sys
    bindir = str(Path(sys.executable).parent)
    env = dict(os.environ, PATH=f"{bindir}:/usr/bin:/bin",
               HERD_FLEET_NO_INSTALL="1")
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "muse"],
        capture_output=True, text=True, env=env,
    )
    assert r.returncode != 0
    assert "HERD_FLEET_NO_INSTALL is set" in r.stderr
    assert "https://dev.meta.ai/install.sh" in r.stderr
