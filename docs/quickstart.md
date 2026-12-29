# Quickstart: first run from zero

Zero to a landed lane. Every command below is copy-paste runnable.
For doctrine and shipping-mode background, see the [README](../README.md).

## 1. Bootstrap one machine

```sh
git clone https://github.com/abeebola/herd-fleet.git && cd herd-fleet && ./bootstrap.sh
```

Non-interactive or explicit backend:

```sh
./bootstrap.sh --orchestrator muse
./bootstrap.sh --orchestrator pi
```

`bootstrap.sh` is idempotent. It picks the orchestrator backend,
installs `herd` as `~/.local/bin/herd`, warms the backend up, and
installs the doctrine. It will not install anything when
`HERD_FLEET_NO_INSTALL=1` is set.

```sh
HERD_FLEET_NO_INSTALL=1 ./bootstrap.sh --orchestrator muse
```

Python gate: `herd` needs `python3`, full-featured at 3.11+.
Below 3.11 only one path degrades: codex trust-seeding is skipped and the
trust dialog falls through to the handled exit-3 path. To install a modern
Python instead:

```sh
./bootstrap.sh --install-python
```

Auth is your job. For `muse`, run `muse login` or set `META_API_KEY`.
For `pi`, set per-provider keys such as `DEEPSEEK_API_KEY`.

## 2. Preflight

```sh
herd doctor
```

Always exits 0. Gate on the `ready` field, not the exit code.
It checks the `herdr` binary, the server, the `muse`/`pi` backends,
the fleet skill, and `DEEPSEEK_API_KEY`.

## 3. Start the orchestrator

From your project directory:

```sh
herd ops
```

Variants:

```sh
herd ops --kind muse
herd ops --kind pi --model deepseek/deepseek-flash
herd ops --session NAME
herd ops --name CUSTOM
```

Outside herdr this also attaches the herdr TUI. Inside a pane it only
starts the tab. Say hello first, then hand over specs.

## 4. The lane loop

One tab per lane. Set the shipping mode once per project
(default `scratch`):

```sh
herd set ship_mode scratch
herd set ship_mode merge
herd set ship_mode pr
```

Spawn (idempotent; naming a live lane re-adopts it):

```sh
herd spawn mylane --kind muse
herd spawn mylane --kind muse --worktree
herd spawn mylane --kind pi --model deepseek/deepseek-flash
```

Send the brief (spec plus acceptance, never a method):

```sh
herd send mylane --file prompt.md
herd send mylane --review --file review-brief.md
echo "Fix the typo in README." | herd send mylane
```

Watch for the lane's done-token in the background:

```sh
herd watch mylane --timeout 1200
herd watch mylane --text --timeout 1200
herd watch lane-a lane-b --any --timeout 1200
```

Triage review findings (blocking findings go back, rest filed away):

```sh
herd triage .herd/findings/findings-mylane-1.json --backlog BACKLOG.md
```

Land, then close:

```sh
herd land mylane
herd close mylane
```

`land` is a no-op note in `scratch` mode and a reminder in `pr` mode.
Only `merge` mode merges locally. `close` refuses a live agent unless
you pass `--force`, and refuses a dirty worktree lane unless you pass
`--force` or `--integrated` (after copying its changes into the project).

## 5. End the run

```sh
herd sweep
```

Read-only machine-clean check. Prints one JSON line.
Exits 0 when clean, 4 while strays remain.

## 6. Useful while running

```sh
herd status
herd adopt <name>
herd notify "title" --body "text"
```

`status` lists ledger lanes plus stray live agents.
`adopt` records a live agent as a lane without starting anything.
