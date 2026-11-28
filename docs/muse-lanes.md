# muse lane flags (all verified against the local CLI)

`KIND_ARGS["muse"]` in `bin/herd`:

| Flag | Why |
|---|---|
| `--trust-workspace` | Pre-seeds workspace trust for the run. Without it the lane blocks on muse's trust dialog (observed: herdr reports the pane `blocked`). Does not persist trust. |
| `--disable-approval` | Prevents routine tool-approval dialogs so lanes don't stall. Drop it to fail closed per the dialog doctrine (orchestrator answers by hand). |
| `--disable-sandbox` | Required: the daemon socket sits outside any sandbox, so a sandboxed agent fails every herd/herdr call with `Operation not permitted` — and with approval off there is no escalation path (observed on a live ops session). Fleet containment is worktrees + review gates, not the sandbox. |
| `--reasoning-effort high` | Tier for owner/peer/reviewer lanes (also the CLI default; stated explicitly so tiering is visible in one place). Scouts override with `low`. |

Model defaults are applied by `herd ops`/`herd spawn`, not `KIND_ARGS`.
Every muse lane and the orchestrator default to the same model:

| Who | Default model | Notes |
|---|---|---|
| Orchestrator (`herd ops`) | `muse-spark-1.3-contributor` | Effort `xhigh`. No `--contributor-mode` flag needed. |
| All lanes (`impl-*`, `frontend*`, `fix-*`, `review-*`, `scout-*`, …) | `muse-spark-1.3-contributor` | One default for every lane. |

Project override: `herd set muse_model <id>` stores a ledger `muse_model` default (next to `ship_mode`) used by `herd ops`/`herd spawn`; `--model` still wins.

An explicit `--model muse-wonder-1.0` still pins `--contributor-mode on`,
because plain Wonder otherwise follows the saved `contributor_mode_enabled`
setting.

Override any of them per launch: `herd spawn <lane> --kind muse
--model <id> [--reasoning-effort <tier>]`, or `herd ops --model <id>
[--reasoning-effort <tier>]`. The override replaces the default pair
outright (never a duplicate flag); the effective model is recorded in the
ledger and the spawn output. Fix rounds keep Spark because they are sent
to the existing implementing lane (or spawned under a `fix-*` name).

Other verified-useful `muse` surfaces for lanes and the orchestrator:

- `muse exec --json` — headless one-shot with JSONL events (orchestrator-side
  recon, or transcript-free checks).
- `muse export` — pull a session transcript to a file (verification fallback
  if the REPORT-END token ever hides from scrollback).
- `muse session-message` — cross-session messages.
- `muse resume --last` / `<session-ref>` — re-enter a lane session.
- `muse --worktree create|existing` — muse-managed worktrees (herd uses its
  own `--worktree` flow instead; don't mix the two on one lane).

Verify after any muse upgrade: `muse --help`, `muse exec --help`, and one
live `herd spawn --kind muse` + `herd watch` round-trip.

## Built-in herdr plugin (muse-native, not ours)

muse ships a built-in `herdr` plugin (verified in the local install):

- `herdr_report.py` is the state-reporting mechanism behind "muse reports
  its own state" — this is what makes our lanes show working/blocked/idle.
  Load-bearing for us; leave it alone.
- `herdr_worker_gate.py` reshapes idle/blocked reports only for panes
  recorded in muse's *native* fleet system (`~/.muse/projects`). Herd
  lanes keep no records there (ledger is `<project>/.herd/`), so the gate
  always misses and sends ungated — no interference, by its own fail-open
  design.
- `session_fork` opens forks as `fork-*` tabs; `herd` adopts lanes by
  ledger name only, so fork tabs can never collide with lanes.
- Net: two fleet systems coexist (muse-native and herd) with separate
  record stores. Use herd's exclusively; never mix them in one session.
