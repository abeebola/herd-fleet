# herd-fleet

Run a team of coding agents as visible, interruptible herdr tabs. One
orchestrator delegates, verifies, lands, and cleans up. You watch,
interrupt, or take the keyboard whenever you want.

Lanes are provider-agnostic: the `KIND_ARGS` roster in `bin/herd` decides
which agent CLI each lane runs. `muse` is the first verified provider;
`claude`/`codex`/`pi` entries are inherited from upstream; DeepSeek, GLM
and others join via provider/model routes — see `docs/providers.md` for
the roster and its status. The orchestrator itself runs on either backend
(`muse` or `pi`) — chosen at bootstrap.

Stack: [herdr](https://herdr.dev) (terminal runtime, one Rust binary) +
the lane doctrine adapted from
[herdr-orchestrate](https://github.com/alexhooi/herdr-orchestrate) (MIT).

## Setup (one command per machine)

```sh
git clone https://github.com/abeebola/herd-fleet.git && cd herd-fleet && ./bootstrap.sh
```

`bootstrap.sh` asks which backend runs the orchestrator (`muse` or `pi`;
`--orchestrator` skips the prompt, non-interactive runs default to `muse`),
then installs the chosen backend if missing (`muse` via Meta's installer,
`pi` via npm — needs node 22.19+), installs herdr (Homebrew if present,
else `install.sh`), verifies the backend has a herdr detection manifest,
installs the orchestrator doctrine into that backend (muse user skill, or
pi skill link in `~/.agents/skills/`), and puts `bin/herd` on your `PATH`.
Re-run it on any new machine — that is the whole port. Set
`HERD_FLEET_NO_INSTALL=1` to make a missing backend fail with manual
instructions instead of installing.

What bootstrap cannot do for you: model auth. `muse` needs `muse login`
(browser) or `META_API_KEY`; pi needs per-provider keys (e.g.
`DEEPSEEK_API_KEY` — see `docs/providers.md`).

Prerequisites: `curl`, and Python 3.9+ as `python3`. Below 3.11 `herd`
runs degraded (codex trust-seeding skipped — muse/pi lanes unaffected);
pass `--install-python` to install 3.12 (Homebrew, else `uv`) instead.

## Daily use

```sh
herd ops [--kind muse|pi]          # orchestrator tab, skill preloaded
herdr                              # or just attach to the running session
```

Run `herd ops` from any terminal: when no herdr server answers it boots
a headless one first. From an interactive terminal outside herdr it then
attaches the TUI focused on the orchestrator tab — a cold `herd ops`
greets you with the orchestrator screen; inside a pane or in scripts it
just prints the JSON. When a TUI is already attached in another
terminal it says so and opens no second viewer. `herd ops`
starts the orchestrator pane with the doctrine already loaded
(muse: first prompt; pi: `--skill`) and adopts the live one on re-runs
instead of duplicating it. When the live agent is gone but its tab
survives (e.g. after a server restart), it reclaims the newest dead
`ops` tab and restarts the agent in it rather than stacking another.
(Background: the skill sits in the catalog
but the body does not auto-load reliably, even with `HERDR_ENV=1` —
hence preloading at launch instead of a spoken ritual. If the doctrine
ever seems inactive mid-session, say "Load the herdr-fleet skill and
operate under it.")

Then just talk: ask questions, hand over specs, or say "orchestrate
this". The orchestrator routes each message — converse directly, handle
ops-own work itself, or spin lanes for implementation. Verify it took:
it should answer with the preflight (`herd status`, project check) and
a routing statement, not jump straight into tools. The lane loop it runs
per delegated task:

```sh
herd spawn <lane> --kind muse [--worktree]   # one tab (+ worktree) per lane; any roster kind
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
  changes: multi-provider `KIND_ARGS` roster with a verified `muse` entry,
  trust/approval flags).
- `skills/herdr-fleet/SKILL.md` — the orchestrator doctrine for
  multi-provider lanes. Installed via `muse skills install --scope user`.
- `docs/` — notes (provider roster + roadmap, muse lane flags, re-syncing
  with upstream).
- `tests/` — vendored `herd` suite (150 tests) plus `test_bootstrap_checks.py`
  (bootstrap regression checks). Run: `python3 -m pytest tests/ -q`.

## Re-syncing with upstream

`bin/herd` and the doctrine started from herdr-orchestrate. To pull
upstream fixes: clone it fresh, diff `bin/herd`, and re-apply the
`KIND_ARGS`/`muse` block (marked `HERD-MUSE` in the file).
