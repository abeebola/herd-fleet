#!/usr/bin/env bash
# herd-fleet bootstrap: idempotent per-machine setup.
# Picks an orchestrator backend (muse|pi), installs herdr, installs the
# doctrine skill into that backend, links bin/herd.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$REPO_DIR/skills/herdr-fleet"

fail() { echo "bootstrap: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

install_muse() {
  echo "    installing muse via https://dev.meta.ai/install.sh"
  curl -fsSL https://dev.meta.ai/install.sh | bash
}

install_pi() {
  # NOTE: pi.dev/install.sh is deliberately NOT run from here: it needs
  # node 22.19+ itself, needs a terminal, and interactively offers to
  # migrate/uninstall pi installs it finds outside PATH (observed). The
  # npm route below works headless; without node we fail with guidance.
  if have node && have npm; then
    echo "    installing pi via npm"
    npm install -g --ignore-scripts @earendil-works/pi-coding-agent
  else
    fail "pi needs node 22.19+ and npm to install.
    Install node first (https://nodejs.org or 'brew install node'), then
    re-run — or install pi by hand: curl -fsSL https://pi.dev/install.sh | sh"
  fi
}

install_python() {
  if have brew; then
    echo "    installing python via Homebrew"
    brew install python3
    return 0
  fi
  if ! have uv; then
    echo "    installing uv via https://astral.sh/uv/install.sh"
    curl -fsSL https://astral.sh/uv/install.sh | sh
    case ":$PATH:" in
      *":$HOME/.local/bin:"*) ;;
      *) export PATH="$HOME/.local/bin:$PATH" ;;
    esac
    hash -r 2>/dev/null || true
  fi
  have uv || fail "uv install did not land on PATH; install Python 3.11+ by hand, then re-run."
  echo "    installing python 3.12 via uv"
  uv python install 3.12
  uv_python="$(uv python find 3.12 2>/dev/null || true)"
  if [ -n "$uv_python" ] && [ ! -e "$HOME/.local/bin/python3" ]; then
    mkdir -p "$HOME/.local/bin"
    ln -s "$uv_python" "$HOME/.local/bin/python3"
    echo "    linked \$HOME/.local/bin/python3"
  fi
}
usage() {
  cat <<EOF
Usage: ./bootstrap.sh [--orchestrator muse|pi] [--install-python]

Without --orchestrator and with an interactive terminal, asks which
backend runs the orchestrator. Without a terminal, defaults to muse.

herd runs on Python 3.9+; below 3.11 codex trust-seeding is skipped
(the trust dialog falls through to the handled path instead).
--install-python installs a modern Python (Homebrew, else uv) instead
of running degraded. HERD_FLEET_NO_INSTALL=1 disables all installing.
EOF
}

ORCHESTRATOR=""
INSTALL_PYTHON=""
while [ $# -gt 0 ]; do
  case "$1" in
    --orchestrator)
      ORCHESTRATOR="${2:-}"; shift 2 ;;
    --orchestrator=*)
      ORCHESTRATOR="${1#--orchestrator=}"; shift ;;
    --install-python)
      INSTALL_PYTHON=1; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      fail "unknown arg $1 (see --help)" ;;
  esac
done

if [ -z "$ORCHESTRATOR" ]; then
  if [ -t 0 ]; then
    read -r -p "Orchestrator backend [muse/pi] (default: muse): " ORCHESTRATOR
    ORCHESTRATOR="${ORCHESTRATOR:-muse}"
  else
    ORCHESTRATOR="muse"
  fi
fi
case "$ORCHESTRATOR" in
  muse|pi) ;;
  *) fail "orchestrator must be muse or pi, got '$ORCHESTRATOR'" ;;
esac
echo "orchestrator backend: $ORCHESTRATOR"

# Python gate: herd needs python3, full-featured at 3.11+ (tomllib).
if ! have python3; then
  if [ -n "$INSTALL_PYTHON" ] && [ -z "${HERD_FLEET_NO_INSTALL:-}" ]; then
    install_python
    hash -r 2>/dev/null || true
  fi
  have python3 || fail "no python3 on PATH and none installed.
    Install Python 3.11+ and re-run (or pass --install-python):
      macOS: brew install python3"
fi
if ! python3 -c "import tomllib" 2>/dev/null; then
  if [ -n "$INSTALL_PYTHON" ] && [ -z "${HERD_FLEET_NO_INSTALL:-}" ]; then
    install_python
    hash -r 2>/dev/null || true
    case ":$PATH:" in
      *":$HOME/.local/bin:"*) ;;
      *) export PATH="$HOME/.local/bin:$PATH" ;;
    esac
    hash -r 2>/dev/null || true
    python3 -c "import tomllib" 2>/dev/null \
      || fail "python install did not yield a 3.11+ python3; check PATH and re-run."
  else
    echo "    WARNING: $(command -v python3) has no tomllib (below 3.11)."
    echo "    herd runs degraded: codex trust-seeding is skipped (dialogs fall through)."
    echo "    Pass --install-python for full functionality."
  fi
fi

echo "==> 1/4 ensuring $ORCHESTRATOR is installed"
if ! have "$ORCHESTRATOR"; then
  if [ -n "${HERD_FLEET_NO_INSTALL:-}" ]; then
    fail "$ORCHESTRATOR not on PATH and HERD_FLEET_NO_INSTALL is set.
    Install it by hand, then re-run:
      muse: curl -fsSL https://dev.meta.ai/install.sh | bash
      pi:   npm install -g --ignore-scripts @earendil-works/pi-coding-agent
            (or: curl -fsSL https://pi.dev/install.sh | sh)"
  fi
  "install_$ORCHESTRATOR"
  # Installers amend PATH for future shells; pick up this shell too.
  case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) export PATH="$HOME/.local/bin:$PATH" ;;
  esac
  hash -r 2>/dev/null || true
fi
have "$ORCHESTRATOR" || fail "$ORCHESTRATOR install did not land on PATH; re-run in a fresh shell."
echo "    $(command -v "$ORCHESTRATOR")"
# Warm up the backend so the launcher's first-use download happens here,
# not inside the doctrine step below (a fresh-machine abort there used to
# skip the herd link). `muse --version` needs no login: the launcher tries
# the download unauthenticated first and only signs in if the CDN demands it.
echo "    warming up $ORCHESTRATOR (first run can take a while to download)..."
"$ORCHESTRATOR" --version \
  || echo "    WARNING: '$ORCHESTRATOR --version' warm-up failed; continuing..."
if [ "$ORCHESTRATOR" = "muse" ]; then
  echo "    NOTE: first run needs 'muse login' (browser) or META_API_KEY"
else
  echo "    NOTE: pi model auth (e.g. DEEPSEEK_API_KEY) is your job; see docs/providers.md"
fi

echo "==> 2/4 installing herdr"
if have herdr; then
  echo "    already installed: $(herdr --version)"
else
  if have brew; then
    brew install herdr
  else
    curl -fsSL https://herdr.dev/install.sh | sh
  fi
fi
herdr agent start --help 2>&1 | grep -q "$ORCHESTRATOR" \
  || fail "installed herdr has no $ORCHESTRATOR agent kind; check 'herdr update'."
echo "    herdr $(herdr --version | awk '{print $2}') with $ORCHESTRATOR kind"

echo "==> 3/4 putting herd on PATH"
TARGET="$HOME/.local/bin/herd"
mkdir -p "$HOME/.local/bin"
ln -sf "$REPO_DIR/bin/herd" "$TARGET"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "    NOTE: add \$HOME/.local/bin to PATH to use herd anywhere" ;;
esac
{ "$TARGET" 2>&1 || true; } | grep -q "^usage: herd" || fail "step 3/4 (herd link) failed: $TARGET is not a working herd link; re-run ./bootstrap.sh."
echo "    herd -> $TARGET"

echo "==> 4/4 installing orchestrator doctrine for $ORCHESTRATOR"
if [ "$ORCHESTRATOR" = "muse" ]; then
  if ! muse skills install "$SKILL_DIR" --scope user --force; then
    echo "    WARNING: first skill install failed; retrying once..." >&2
    muse skills install "$SKILL_DIR" --scope user --force \
      || fail "step 4/4 (muse doctrine) failed: the skill install did not succeed. Run 'muse login', then re-run ./bootstrap.sh."
  fi
  muse skills list --source user 2>/dev/null | grep -q "herdr-fleet" \
    || fail "step 4/4 (muse doctrine) failed: muse skill install did not stick. Run 'muse login', then re-run ./bootstrap.sh."
  echo "    muse user skill installed"
else
  mkdir -p "$HOME/.agents/skills"
  ln -sfn "$SKILL_DIR" "$HOME/.agents/skills/herdr-fleet"
  [ -f "$HOME/.agents/skills/herdr-fleet/SKILL.md" ] \
    || fail "step 4/4 (pi doctrine) failed: pi skill link broken"
  echo "    pi skill linked: \$HOME/.agents/skills/herdr-fleet"
  echo "    NOTE: force-load mid-session with /skill:herdr-fleet"
fi

echo
echo "Done. Next: run 'herdr', keep the first tab as the orchestrator ($ORCHESTRATOR),"
echo "and say 'orchestrate this' with a spec."
