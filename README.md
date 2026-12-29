# herd-fleet

herd-fleet runs a team of coding agents as visible, interruptible tabs in one terminal. You talk to a single orchestrator, it fans work out to agent lanes, and you can watch any lane live, interrupt it, or take the keyboard whenever you want.

If you have used a task queue that hides its workers, this is the opposite: every worker is a real interactive session in its own tab, and nothing happens where you cannot see it.

The stack is [herdr](https://herdr.dev) (a terminal workspace manager, one Rust binary) plus a small lane CLI (`bin/herd`) and an orchestrator doctrine (a skill). The lane plumbing is adapted from [herdr-orchestrate](https://github.com/alexhooi/herdr-orchestrate) (MIT, see [UPSTREAM-LICENSE](UPSTREAM-LICENSE)).

## Install

One command per machine:

```sh
git clone https://github.com/abeebola/herd-fleet.git && cd herd-fleet && ./bootstrap.sh
```

`bootstrap.sh` is idempotent, so re-running it on a new machine is the whole port. Before the numbered steps it checks `python3`: if none is installed, bootstrap stops and tells you to install Python 3.11+ (or re-run with `--install-python`); if one is present but below 3.11, it warns and runs degraded unless `--install-python` is passed.

1. Picks the backend that runs your orchestrator (`muse` or `pi`) and installs it if missing: `muse` via Meta's `curl | bash` installer, `pi` via a global npm install. With a terminal it asks which backend (default `muse`); without one it uses `muse`. Pass `--orchestrator muse|pi` to skip the prompt, or set `HERD_FLEET_NO_INSTALL=1` to fail with manual instructions instead of installing anything. It then warms the backend up, so the first download happens here and can take a while.
2. Installs herdr if it is missing: via Homebrew when available, otherwise with herdr's `install.sh`.
3. Links `bin/herd` onto your `PATH` as `~/.local/bin/herd`. If `~/.local/bin` is not on your `PATH`, it tells you to add it.
4. Installs the orchestrator doctrine into the chosen backend: a `muse` user skill, or a symlink at `~/.agents/skills/herdr-fleet` for `pi`.

Tab-completion for `herd` verbs, `--kind` values, and lane names (bash, and zsh via `bashcompinit`): `source contrib/herd-completion.bash` from `~/.bashrc`/`~/.zshrc` — install lines are in the file header.

Two things bootstrap will not do for you:

- **Model auth.** For `muse`, run `muse login` (browser) or set `META_API_KEY` (bootstrap prints this note; see muse's own login docs). For `pi`, set per-provider keys such as `DEEPSEEK_API_KEY`; see [docs/providers.md](docs/providers.md).
- **Install backends silently against your will.** Set `HERD_FLEET_NO_INSTALL=1` and a missing backend fails with manual install instructions instead.

Prerequisites: `git`, `curl`, and `python3` (3.9 or newer). On Python below 3.11, `herd` still runs but degraded: codex trust pre-seeding (pre-answering the folder-trust dialog so lanes never stall on it) is skipped, which is harmless for `muse`/`pi` lanes. Pass `--install-python` to install a modern Python (Homebrew, otherwise `uv`) instead of running degraded. Choosing the `pi` backend additionally needs node 22.19+ (and npm for bootstrap's install route; installing `pi` by hand via pi.dev/install.sh skips npm but still needs node).

Pinned installs and rollback: `bootstrap.sh` installs `main` by default; `./bootstrap.sh --version vX.Y.Z` installs (or rolls back to) a release tag, and `herd version` prints what is installed. Full checklist in [docs/releases.md](docs/releases.md).

## Your first orchestrator

From your project directory, run:

```sh
herd ops
```

If you are in an ordinary terminal, this starts (or re-adopts) your project's orchestrator tab with the doctrine already loaded, then attaches the herdr terminal interface (the TUI) itself, focused on that tab. If you are already inside a herdr pane, it just starts or adopts the tab and prints; attach a viewer separately from another terminal with plain `herdr`.

Say hello, ask a question, or hand over a spec with "orchestrate this". Questions get a direct answer; work the orchestrator takes on or delegates is announced in one line first. Once per session it runs a preflight (a startup check: integration status plus `herd status`) behind that. If the doctrine ever seems inactive mid-session, tell it:

> Load the herdr-fleet skill and operate under it.

### Projects and sessions (reference)

- **One TUI, several projects.** Each project gets its own orchestrator, named `ops-<directory>-<hash>` (for example `ops-herd-fleet-4f2a1b9c3d5e`). Other directories never steal yours. `herd ops --name CUSTOM` overrides the name. An agent literally named `ops` from before this scheme is adopted only when its pane directory definitely matches this project (an unknown directory is refused); if a live same-named agent belongs to another project, `herd ops` stops and tells you to close it or pass `--name`.
- **A second terminal with its own viewer.** `herd ops --session NAME` (or `HERD_SESSION=NAME`) targets that named herdr session. Outside herdr it boots the session's server if needed and attaches that session's viewer, independent of the default session's. Inside a pane it only starts or adopts the agent there; attach separately with `herdr --session NAME`. The session setting affects `herd ops` only: every other `herd` command uses its own pane's session, so an exported `HERD_SESSION` never reroutes lane commands.

`herd ops` takes `--kind` for the orchestrator pane: use `muse` or `pi`, the two doctrine-backed kinds. Other herdr kinds are accepted but start without the doctrine preloaded. `--model` works for `muse`/`pi`; `--reasoning-effort` works for `muse`.

### Phone as a second terminal

Your phone can be a second shell on the same daemon: Termius or Blink over SSH, driving the same tabs — not a mirror of the desktop window. Enable Remote Login on the Mac, SSH in over your LAN, `cd` to the project (or export `HERD_PROJECT`), confirm `herd doctor`, and attach with plain `herdr` (`herdr --session NAME` when the desktop uses a named session). Full setup, env, and limits are in [docs/phone-terminal.md](docs/phone-terminal.md).

## How it works

The simplified view has four seats: **you (the captain)** talk to one **orchestrator** (the `ops` tab), which hands whole specs to **owner lanes**, which split work across **peer lanes** as needed. The orchestrator never implements anything itself, and lanes do all product work. A lane that needs help spawns its own sub-lanes, which are ordinary tabs namespaced under it.

A **lane** is a real interactive agent session, not a background job. Click any tab to watch it work, scroll its output, or type into it. New tab is `prefix+c`, switch with `prefix+n` / `prefix+p`, detach with `prefix+q`; everything keeps running after you detach.

On a new machine or after an install change, run `herd doctor` first: it reports what would block a spawn (server, backend CLIs, skill, keys) — gate on its `ready` field.

The loop the orchestrator runs per delegated task looks like this:

```sh
herd spawn <lane> --kind muse [--worktree]   # one tab per lane; --worktree gives it a branch too
herd send  <lane> --file prompt.md           # the brief: spec plus acceptance, never a method
herd watch <lane> --timeout 1200             # wait for the lane's done-token (its finished signal) in the background
herd triage <project>/.herd/findings/findings-<lane>-N.json --backlog <file>  # blocking findings go back, rest filed away
herd land  <lane>                            # merge-mode landing (a no-op note in scratch/pr — see below)
herd close <lane>                            # retire the tab and worktree
```

`spawn` is idempotent: naming a live lane of the same kind in this project re-adopts it (a kind mismatch or a foreign pane is refused, not duplicated). This is also how a fresh session resumes work, from the ledger (herd's per-project record of lanes, `.herd/ledger.json` in the project root). `watch` exits with distinct codes for agent-gone, blocked-on-a-dialog, and timeout, so a stalled lane is never silent. `send --review` routes review findings into a JSON file instead of chat prose, and `triage` splits those findings into handbacks (blocking findings sent back to the lane) versus backlog entries. A run ends with `herd sweep`, a read-only machine-clean check (stray simulators/browsers, listening dev servers, open ledger lanes) that prints one JSON line and exits 4 while anything is still up. A phone reaches the fleet over Telegram: `herd telegram` long-polls a BotFather bot and routes chat to lanes (plus a `notify` sink); see [docs/telegram.md](docs/telegram.md).

Work lands in one of three **shipping modes**, set per project with `herd set ship_mode <mode>` (default `scratch`):

- **scratch** — lanes edit the project tree directly. You review the git diff when the run is done. Good for solo exploration.
- **merge** — lanes work on `lane/<name>` branches in managed worktrees, and `herd land` merges only after review clears. Good for anything you would hesitate to have edited in place.
- **pr** — like merge, but `herd land` is only a reminder: the lane itself pushes (`git push -u origin lane/<name>`) and opens the pull request, and the PR review, not herd, is the gate.

Before anything is called done, the orchestrator drives the finished product itself and an independent review lane checks the combined diff; a run ends with a cleanup sweep. The full doctrine lives in the skill at [skills/herdr-fleet/SKILL.md](skills/herdr-fleet/SKILL.md); you normally never need to read it, because the orchestrator operates under it.

## Providers

Lanes are provider-agnostic: a roster in `bin/herd` maps each herdr agent kind to its launch flags, so any kind herdr detects can run a lane. The orchestrator backend (`muse` or `pi`, chosen at bootstrap) is independent of which kinds the lanes use.

| Route | Status |
|---|---|
| `muse` | Verified, including trust/approval flags and per-role model defaults |
| `pi` with DeepSeek (`--model deepseek/deepseek-flash`) | Verified (2026-10-08) via a full spawn, send, watch round-trip |
| `claude`, `codex` | Inherited from upstream, not yet verified on this fleet |
| GLM via pi | Model defaults supported; live verification pending (no pi or z.ai key on the dev machine) |

Details, model defaults, and how to verify a new provider are in [docs/providers.md](docs/providers.md). Muse-specific lane flags are documented in [docs/muse-lanes.md](docs/muse-lanes.md).

## Project layout

- `bootstrap.sh` — idempotent per-machine setup (backend, herdr, `herd` link, doctrine).
- `bin/herd` — the lane CLI: spawn, send, watch, triage, land, close, plus `ops` and `status`. Vendored from herdr-orchestrate (MIT); the local changes are the verified `muse` roster entry (plus the neutral `pi` default), `muse` per-role model defaults, trust/approval flags, per-project orchestrator identity, and `--session` routing. `grep -n HERD-FLEET bin/herd` lists every local region.
- `skills/herdr-fleet/SKILL.md` — the orchestrator doctrine the `ops` tab operates under.
- `docs/` — [docs/quickstart.md](docs/quickstart.md), [docs/troubleshooting.md](docs/troubleshooting.md), [docs/architecture.md](docs/architecture.md), [docs/mobile-app.md](docs/mobile-app.md), [docs/browser.md](docs/browser.md), [docs/releases.md](docs/releases.md), plus the provider roster and roadmap, muse lane flags, phone-as-second-terminal SSH access, and the improvement backlog with re-syncing notes.
- `tests/` — the `herd` test suite plus bootstrap regression checks.

## Development and testing

Run the suite from the repo root:

```sh
pytest tests/ -q
```

That runs 247 tests. If `pytest` is not on your `PATH`, install it for your Python (`pip install pytest` or equivalent) and re-run. Path convention: use repo-relative paths in docs and code comments, and `~` or `$HOME` for home directories (never a hardcoded absolute home-directory path).

To pull upstream fixes for the vendored parts: clone herdr-orchestrate fresh, diff its `bin/herd` against ours, and re-apply every `HERD-FLEET`-marked region (roster and `muse` entry, `muse` model defaults, orchestrator identity and session routing). `grep -n HERD-FLEET bin/herd` is the checklist. Known issues and planned hardening for `bin/herd` are tracked in [docs/herd-improvements.md](docs/herd-improvements.md), which is analysis only: nothing in it implies a behavior change until it lands as a reviewed edit.
