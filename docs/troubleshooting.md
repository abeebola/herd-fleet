# Troubleshooting

Symptom, then diagnosis, then fix. Each entry names the code path.
Line numbers track `bin/herd` unless noted.

## Agent-start timeouts

Symptom: `herd spawn` prints a startup-timeout note, retries once,
then dies with `agent start failed`.

Diagnosis: herd budgets 180s per kind by default
(`bin/herd:94`), overridable with `--timeout` milliseconds or
`HERD_AGENT_START_TIMEOUT_MS` (`bin/herd:99`). It retries
`agent_pane_busy` races up to 10 times (`bin/herd:1190`), and retries a
fresh spawn once when the error text contains `timed out waiting for
agent startup` (`bin/herd:1198`). The retry cleans up the partial tab
first.

Fix: rerun the spawn. If cold starts keep exceeding the budget, raise it.

```sh
herd spawn mylane --kind muse --timeout 300000
HERD_AGENT_START_TIMEOUT_MS=300000 herd spawn mylane --kind muse
```

300000ms is the herdr ceiling. Values above it clamp with a note
(`bin/herd:111`).

## `invalid_agent_name`

Symptom: `invalid lane name ...` or `invalid --name ...`.

Diagnosis: herd fails fast before creating a tab
(`bin/herd:1008`). Names must start with a lowercase letter, hold only
lowercase letters, digits, `-` or `_`, and run 1-32 characters
(`bin/herd:1269`). This matches herdr's own `invalid_agent_name` rule.

Fix: rename the lane. `MyLane` becomes `mylane`. `a...33chars` becomes
shorter.

## Merge conflicts on lanes

Symptom: `herd land` exits 3 with a JSON blob naming `conflict`,
`lane`, `branch`, and `files`.

Diagnosis: `merge` runs `git merge --no-ff --no-edit <branch>`
(`bin/herd:2129`). When `.git/MERGE_HEAD` exists it lists unmerged
files, aborts the merge, and exits 3 (`bin/herd:2131`). A non-conflict
merge failure exits 1 (`bin/herd:2139`).

Fix: resolve in the project tree, then land again from the base branch.

```sh
git status --short
# fix the listed files, then
git add <files> && git commit --no-edit
herd land mylane
```

Related exit-4 land refusals: missing worktree metadata (`bin/herd:2099`),
review gate (`bin/herd:2111`), uncommitted lane changes (`bin/herd:2116`),
wrong project branch (`bin/herd:2121`), dirty project tree (`bin/herd:2125`).

## Watch exit codes 2, 3, 4

`herd watch` uses three families. Text after `--` is the `die` call site.

Exit 2 means the agent is gone. The pane died or the prompt was never
landed. Sites: `die_agent_gone` (`bin/herd:677`), refocus not delivered
(`bin/herd:1652`), prompt not delivered (`bin/herd:1698`). Check the
pane tail in the JSON output, then respawn or resend.

Exit 3 means blocked on a dialog. `watch` never answers dialogs
(`bin/herd:1922`). After 3 consecutive `blocked` polls it notifies and
exits 3 (`bin/herd:1925`). The `send` path exits 3 the same way
(`bin/herd:671`). Read the pane, answer the dialog yourself, then resend.

Exit 4 is the gate family. Retry or re-arm, never force through.

- `superseded`: a newer `send` replaced the token (`bin/herd:1874`).
  Re-watch the lane.
- `idle-no-report`: quiet for 12 polls with no token and no movement
  (`bin/herd:1913`). Refocus or resend, then re-attach.
- `timeout`: deadline passed (`bin/herd:1941`). The JSON carries
  `agent_status` and `advanced`. `advanced:true` means re-arm, not
  escalate. Long fix rounds want `--timeout 3600`.
- `findings-file`: review findings landed as a file instead of a token.
  This is success with `reason: findings-file`.
- `close` refusals are also exit 4: live agent (`bin/herd:2176`),
  unintegrated worktree changes (`bin/herd:2186`), uncommitted work
  (`bin/herd:2189`).
- `land` gate refusals listed above are exit 4.
- `sweep` exits 4 while anything is still up (`bin/herd:2869`).

Unknown-command usage exits 2 (`bin/herd:3048`).

## Bare-verb usage errors

Symptom: `herd <verb>` with no positional, or with flags but no
positional (for example `herd spawn --kind muse` with no lane, or
`herd send --file prompt.md` with no lane), prints `usage: ...` to
stderr and exits 1 — never a traceback.

Diagnosis: `spawn` (`bin/herd:937-938`), `send` (`bin/herd:1609-1611`), `land`
(`bin/herd:2077-2078`), `close` (`bin/herd:2162-2163`), `triage`
(`bin/herd:2012-2014`), and `set` (`bin/herd:1982-1984`) all fail fast with
`die("usage: ...")` when the positional is missing or flag-first.
Pinned by `tests/test_argv_usage.py`.

Fix: re-run with the positional.

```sh
herd spawn <lane> --kind muse
herd send <lane> --file prompt.md
herd land <lane>
herd close <lane>
```

## Strays in `herd status`

Symptom: a `strays` section under the lane rows.

Diagnosis: strays are live agents the ledger does not know
(`bin/herd:1959`). Your own per-project orchestrator tab is excluded
(`bin/herd:1967`). Everything else is adopt-or-close.

Fix: record it or close the tab by hand.

```sh
herd adopt <name>
herd adopt <name> --kind muse
```

`adopt` never starts anything (`bin/herd:2277`). The adopted tab is not
ours, so `herd close` refuses it (`bin/herd:2170`). Close it from the
herdr TUI instead.

## Token and auth failures

Symptom: lanes stall, backends missing, or model routes wrong.

Diagnosis paths:

- `herd doctor` reports each backend and key separately, always exiting 0
  (`bin/herd:2245`). `DEEPSEEK_API_KEY` is its own check (`bin/herd:2270`).
  Gate on `ready`.
- Bootstrap prints the auth note per backend (`bootstrap.sh:158`): `muse`
  needs `muse login` or `META_API_KEY`, `pi` needs provider keys such as
  `DEEPSEEK_API_KEY`.
- With `HERD_FLEET_NO_INSTALL=1`, a missing backend fails with manual
  install instructions instead of installing (`bootstrap.sh:133`).
- Model verification is advisory, never fatal (`bin/herd:549`). A false
  `model_verified` means confirm the pane banner by hand before sending.

Fix: install or log in, export the key in the shell that starts the
server, then rerun `herd doctor` until `ready` is true.

```sh
muse login
export DEEPSEEK_API_KEY=...
herd doctor
```
