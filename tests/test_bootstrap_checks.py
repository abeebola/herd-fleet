"""Focused regression tests for bootstrap.sh checks (herd-fleet local).

Covers two real bootstrap failures fixed during development:
1. `herd` prints usage but exits 2, so a naive `herd | grep` check fails
   under `set -o pipefail` — the `|| true` guard is load-bearing.
2. `muse skills install` refuses a reinstall without `--force`, breaking
   bootstrap idempotency.
"""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERD = REPO / "bin" / "herd"
BOOTSTRAP = REPO / "bootstrap.sh"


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
