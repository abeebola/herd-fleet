# herd-muse

Run a team of `muse` coding agents as visible, interruptible herdr tabs.
One orchestrator delegates, verifies, lands, and cleans up. You watch,
interrupt, or take the keyboard whenever you want.

Stack: [herdr](https://herdr.dev) (terminal runtime, one Rust binary) +
the lane doctrine adapted from
[herdr-orchestrate](https://github.com/alexhooi/herdr-orchestrate) (MIT)
for `muse`-first fleets.

## Setup (one command per machine)

```sh
git clone https://github.com/abeebola/herd-muse.git && cd herd-muse && ./bootstrap.sh
```

`bootstrap.sh` installs herdr (Homebrew if present, else `install.sh`),
verifies `muse` is on `PATH` with a herdr detection manifest, installs the
orchestrator doctrine as a user skill, and puts `bin/herd` on your `PATH`.
Re-run it on any new machine — that is the whole port.

Prerequisite it does not install: `muse` itself.

## Daily use

```sh
herdr                              # attach; first tab is the orchestrator
```

In the orchestrator tab (running `muse`), hand over a spec and say
"orchestrate this". The lane loop the orchestrator runs per task:

```sh
herd spawn <lane> --kind muse [--worktree]   # one tab (+ worktree) per lane
herd send  <lane> --file prompt.md           # brief + acceptance, never a method
herd watch <lane> --timeout 1200             # background wait on sentinel + settled state
herd triage …                                # blocking findings back, rest to backlog
herd land  <lane>                            # review-gated merge
herd close <lane>                            # retire tab + worktree
```

Lanes are real interactive `muse` sessions: click any tab to watch, scroll,
or type. `prefix+c` new tab, `prefix+n/p` switch, `prefix+q` detach
(everything keeps running).

## Layout

- `bootstrap.sh` — idempotent per-machine setup.
- `bin/herd` — lane CLI (vendored from herdr-orchestrate, MIT; local
  changes: `muse` roster in `KIND_ARGS`, muse trust/approval flags).
- `skills/herdr-orchestrate-muse/SKILL.md` — the orchestrator doctrine,
  adapted for muse lanes. Installed via `muse skills install --scope user`.
- `docs/` — notes (muse lane flags, re-syncing with upstream).
- `tests/` — vendored `herd` suite (150 tests) plus `test_bootstrap_checks.py`
  (bootstrap regression checks). Run: `python3 -m pytest tests/ -q`.

## Re-syncing with upstream

`bin/herd` and the doctrine started from herdr-orchestrate. To pull
upstream fixes: clone it fresh, diff `bin/herd`, and re-apply the
`KIND_ARGS`/`muse` block (marked `HERD-MUSE` in the file).
