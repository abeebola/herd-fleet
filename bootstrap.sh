#!/usr/bin/env bash
# herd-fleet bootstrap: idempotent per-machine setup.
# Installs herdr, verifies muse, installs the doctrine skill, links bin/herd.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

fail() { echo "bootstrap: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

echo "==> 1/4 checking for muse (v1 orchestrator backend, not installed here)"
have muse || fail "muse not on PATH; install Muse Code first, then re-run."
echo "    $(which muse)"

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
herdr agent start --help 2>&1 | grep -q "muse" \
  || fail "installed herdr has no muse agent kind; check 'herdr update'."
echo "    herdr $(herdr --version | awk '{print $2}') with muse kind"

echo "==> 3/4 installing orchestrator doctrine as a user skill"
muse skills install "$REPO_DIR/skills/herdr-fleet" --scope user --force
echo "    skill installed"

echo "==> 4/4 putting herd on PATH"
TARGET="$HOME/.local/bin/herd"
mkdir -p "$HOME/.local/bin"
ln -sf "$REPO_DIR/bin/herd" "$TARGET"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "    NOTE: add \$HOME/.local/bin to PATH to use herd anywhere" ;;
esac
{ "$TARGET" 2>&1 || true; } | grep -q "^usage: herd" || fail "herd link broken: $TARGET"
echo "    herd -> $TARGET"

echo
echo "Done. Next: run 'herdr', keep the first tab as the orchestrator (muse),"
echo "and say 'orchestrate this' with a spec."
