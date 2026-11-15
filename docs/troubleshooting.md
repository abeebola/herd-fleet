# Troubleshooting

Symptom, then diagnosis, then fix. Each entry names the code path.
Line numbers track `bin/herd` unless noted.

## Agent-start timeouts

Symptom: `herd spawn` prints a startup-timeout note, retries once,
then dies with `agent start failed`.

Diagnosis: herd budgets 180s per kind by default
(`bin/herd:25`), overridable with `--timeout` milliseconds or
`HERD_AGENT_START_TIMEOUT_MS` (`bin/herd:30`). It retries
`agent_pane_busy` races up to 10 times (`bin/herd:1264`), and retries a
fresh spawn once when the error text contains `timed out waiting for
agent startup` (`bin/herd:1093`). The retry cleans up the partial tab
first.

Fix: rerun the spawn. If cold starts keep exceeding the budget, raise it.

```sh
herd spawn mylane --kind muse --timeout 300000
HERD_AGENT_START_TIMEOUT_MS=300000 herd spawn mylane --kind muse
```

300000ms is the herdr ceiling. Values above it clamp with a note
(`bin/herd:42`).

## `invalid_agent_name`

Symptom: `invalid lane name ...` or `invalid --name ...`.

Diagnosis: herd fails fast before creating a tab
(`bin/herd:1163`). Names must start with a lowercase letter, hold only
lowercase letters, digits, `-` or `_`, and run 1-32 characters
(`bin/herd:1166`). This matches herdr's own `invalid_agent_name` rule.

Fix: rename the lane. `MyLane` becomes `mylane`. `a...33chars` becomes
shorter.

## Merge conflicts on lanes

Symptom: `herd land` exits 3 with a JSON blob naming `conflict`,
`lane`, `branch`, and `files`.

Diagnosis: `merge` runs `git merge --no-ff --no-edit <branch>`
(`bin/herd:1994`). When `.git/MERGE_HEAD` exists it lists unmerged
files, aborts the merge, and exits 3 (`bin/herd:1996`). A non-conflict
merge failure exits 1 (`bin/herd:2004`).

Fix: resolve in the project tree, then land again from the base branch.

```sh
git status --short
# fix the listed files, then
git add <files> && git commit --no-edit
herd land mylane
```

Related exit-4 land refusals: missing worktree metadata (`bin/herd:1964`),
review gate (`bin/herd:1976`), uncommitted lane changes (`bin/herd:1981`),
wrong project branch (`bin/herd:1986`), dirty project tree (`bin/herd:1990`).

## Watch exit codes 2, 3, 4

`herd watch` uses three families. Text after `--` is the `die` call site.

Exit 2 means the agent is gone. The pane died or the prompt never
landed. Sites: `die_agent_gone` (`bin/herd:592`), refocus not delivered
(`bin/herd:1528`), prompt not delivered (`bin/herd:1574`). Check the
pane tail in the JSON output, then respawn or resend.

Exit 3 means blocked on a dialog. `watch` never answers dialogs
(`bin/herd:1797`). After 3 consecutive `blocked` polls it notifies and
exits 3 (`bin/herd:1801`). The `send` path exits 3 the same way
(`bin/herd:586`). Read the pane, answer the dialog yourself, then resend.

Exit 4 is the gate family. Retry or re-arm, never force through.

- `superseded`: a newer `send` replaced the token (`bin/herd:1691`).
  Re-watch the lane.
- `idle-no-report`: quiet for 12 polls with no token and no movement
  (`bin/herd:1789`). Refocus or resend, then re-attach.
- `timeout`: deadline passed (`bin/herd:1817`). The JSON carries
  `agent_status` and `advanced`. `advanced:true` means re-arm, not
  escalate. Long fix rounds want `--timeout 3600`.
- `findings-file`: review findings landed as a file instead of a token.
  This is success with `reason: findings-file`.
- `close` refusals are also exit 4: live agent (`bin/herd:2039`),
  unintegrated worktree changes (`bin/herd:2049`), uncommitted work
  (`bin/herd:2052`).
- `land` gate refusals listed above are exit 4.
- `sweep` exits 4 while anything is still up (`bin/herd:2267`).

Unknown-command usage exits 2 (`bin/herd:2293`).

## Strays in `herd status`

Symptom: a `strays` section under the lane rows.

Diagnosis: strays are live agents the ledger does not know
(`bin/herd:1835`). Your own per-project orchestrator tab is excluded
(`bin/herd:1843`). Everything else is adopt-or-close.

Fix: record it or close the tab by hand.

```sh
herd adopt <name>
herd adopt <name> --kind muse
```

`adopt` never starts anything (`bin/herd:2140`). The adopted tab is not
ours, so `herd close` refuses it (`bin/herd:2032`). Close it from the
herdr TUI instead.

## Token and auth failures

Symptom: lanes stall, backends missing, or model routes wrong.

Diagnosis paths:

- `herd doctor` reports each backend and key separately, always exiting 0
  (`bin/herd:2108`). `DEEPSEEK_API_KEY` is its own check (`bin/herd:2133`).
  Gate on `ready`.
- Bootstrap prints the auth note per backend (`bootstrap.sh:158`): `muse`
  needs `muse login` or `META_API_KEY`, `pi` needs provider keys such as
  `DEEPSEEK_API_KEY`.
- With `HERD_FLEET_NO_INSTALL=1`, a missing backend fails with manual
  install instructions instead of installing (`bootstrap.sh:133`).
- Model verification is advisory, never fatal (`bin/herd:1099`). A false
  `model_verified` means confirm the pane banner by hand before sending.

Fix: install or log in, export the key in the shell that starts the
server, then rerun `herd doctor` until `ready` is true.

```sh
muse login
export DEEPSEEK_API_KEY=...
herd doctor
```
