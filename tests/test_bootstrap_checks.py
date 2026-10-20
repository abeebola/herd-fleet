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
    # Exact pipeline shape used by bootstrap.sh step 3/4.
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


def _flaky_muse_dir(state_dir):
    # A stub muse whose FIRST `skills install` fails (fresh-machine
    # launcher/auth hiccup) but later installs succeed; `--version`
    # (warm-up) and `skills list` always succeed.
    import os
    import stat
    import tempfile
    d = tempfile.mkdtemp(prefix="flakymuse")
    os.makedirs(state_dir, exist_ok=True)
    count = os.path.join(state_dir, "install_count")
    p = os.path.join(d, "muse")
    with open(p, "w") as f:
        f.write(
            "#!/bin/sh\n"
            'if [ "$1" = "--version" ]; then echo "muse 0.0.0-test"; exit 0; fi\n'
            'if [ "$1" = "skills" ] && [ "$2" = "install" ]; then\n'
            f'  n=$(cat "{count}" 2>/dev/null || echo 0)\n'
            "  n=$((n + 1))\n"
            f'  echo "$n" > "{count}"\n'
            '  if [ "$n" -le 1 ]; then echo "boom: first install fails" >&2; exit 1; fi\n'
            "  exit 0\n"
            "fi\n"
            'if [ "$1" = "skills" ] && [ "$2" = "list" ]; then echo "herdr-fleet"; exit 0; fi\n'
            'echo "unexpected muse args: $*" >&2; exit 1\n'
        )
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


def _stub_herdr_dir():
    # A stub herdr that reports the muse agent kind.
    import os
    import stat
    import tempfile
    d = tempfile.mkdtemp(prefix="stubherdr")
    p = os.path.join(d, "herdr")
    with open(p, "w") as f:
        f.write('#!/bin/sh\necho "herdr 0.0.0 muse pi"\n')
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


def test_bootstrap_survives_first_skill_install_failure():
    # Fresh-machine regression: the first `muse skills install` fails
    # (launcher download / first-run auth). Bootstrap must either retry
    # to success or fail with an actionable step message — and either
    # way the `herd` symlink step must already have run.
    import os
    import sys
    import tempfile
    state_dir = tempfile.mkdtemp(prefix="musestate")
    home = tempfile.mkdtemp(prefix="fakehome")
    bindir = str(Path(sys.executable).parent)
    stub_path = f"{_flaky_muse_dir(state_dir)}:{_stub_herdr_dir()}:{bindir}:/usr/bin:/bin"
    env = dict(os.environ, PATH=stub_path, HOME=home,
               HERD_FLEET_NO_INSTALL="1")
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "muse"],
        capture_output=True, text=True, env=env,
    )
    output = (r.stdout or "") + (r.stderr or "")
    recovered = r.returncode == 0
    actionable = "muse login" in output and "bootstrap.sh" in output
    assert recovered or actionable, output[-2000:]
    assert (Path(home) / ".local" / "bin" / "herd").is_symlink(), output[-2000:]
    if recovered:
        with open(os.path.join(state_dir, "install_count")) as f:
            assert int(f.read().strip()) >= 2, "recovery must go through the retry"


def _recording_muse_dir(state_dir, version_rc=0, install_rc=0):
    # A stub muse that logs every invocation to an order file. `--version`
    # exits version_rc (to prove a warm-up failure cannot abort bootstrap),
    # `skills install` exits install_rc, `skills list` reports herdr-fleet.
    import os
    import stat
    import tempfile
    d = tempfile.mkdtemp(prefix="recmuse")
    os.makedirs(state_dir, exist_ok=True)
    order = os.path.join(state_dir, "order")
    p = os.path.join(d, "muse")
    with open(p, "w") as f:
        f.write(
            "#!/bin/sh\n"
            f'echo "$*" >> "{order}"\n'
            f'if [ "$1" = "--version" ]; then echo "muse 0.0.0-test"; exit {version_rc}; fi\n'
            'if [ "$1" = "skills" ] && [ "$2" = "install" ]; then\n'
            f'  exit {install_rc}\n'
            "fi\n"
            'if [ "$1" = "skills" ] && [ "$2" = "list" ]; then echo "herdr-fleet"; exit 0; fi\n'
            'echo "unexpected muse args: $*" >&2; exit 1\n'
        )
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


def _run_bootstrap_with_stubs(muse_dir):
    import os
    import sys
    import tempfile
    home = tempfile.mkdtemp(prefix="fakehome")
    bindir = str(Path(sys.executable).parent)
    stub_path = f"{muse_dir}:{_stub_herdr_dir()}:{bindir}:/usr/bin:/bin"
    env = dict(os.environ, PATH=stub_path, HOME=home,
               HERD_FLEET_NO_INSTALL="1")
    r = subprocess.run(
        [str(BOOTSTRAP), "--orchestrator", "muse"],
        capture_output=True, text=True, env=env,
    )
    return r, home


def test_bootstrap_doctrine_failure_is_actionable_and_keeps_herd():
    # Every `muse skills install` fails: bootstrap must exit non-zero,
    # name step 4/4 with the `muse login` + re-run remedy — and the herd
    # symlink (now step 3/4, before doctrine) must still be in place.
    import os
    import tempfile
    state_dir = tempfile.mkdtemp(prefix="musestate")
    muse_dir = _recording_muse_dir(state_dir, install_rc=1)
    r, home = _run_bootstrap_with_stubs(muse_dir)
    output = (r.stdout or "") + (r.stderr or "")
    assert r.returncode != 0, output[-2000:]
    # One contiguous failure line: step name and remedy together, so the
    # step banner or the earlier 'muse login' NOTE cannot satisfy this.
    assert "step 4/4 (muse doctrine) failed" in output, output[-2000:]
    assert "muse login" in output, output[-2000:]
    assert "re-run ./bootstrap.sh" in output, output[-2000:]
    assert (Path(home) / ".local" / "bin" / "herd").is_symlink(), output[-2000:]


def test_bootstrap_warmup_runs_first_and_cannot_abort():
    # Warm-up (`--version`) must run before doctrine (`skills install`),
    # and a warm-up failure must not abort bootstrap: the stub fails
    # `--version` yet bootstrap still succeeds.
    import os
    import tempfile
    state_dir = tempfile.mkdtemp(prefix="musestate")
    muse_dir = _recording_muse_dir(state_dir, version_rc=1)
    r, home = _run_bootstrap_with_stubs(muse_dir)
    output = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0, output[-2000:]
    with open(os.path.join(state_dir, "order")) as f:
        calls = [ln.strip() for ln in f if ln.strip()]
    first_version = next(i for i, c in enumerate(calls) if c.startswith("--version"))
    first_install = next(i for i, c in enumerate(calls) if c.startswith("skills install"))
    assert first_version < first_install, calls
    assert (Path(home) / ".local" / "bin" / "herd").is_symlink(), output[-2000:]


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
