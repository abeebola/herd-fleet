# muse lane flags (all verified against the local CLI)

`KIND_ARGS["muse"]` in `bin/herd`:

| Flag | Why |
|---|---|
| `--trust-workspace` | Pre-seeds workspace trust for the run. Without it the lane blocks on muse's trust dialog (observed: herdr reports the pane `blocked`). Does not persist trust. |
| `--disable-approval` | Prevents routine tool-approval dialogs so lanes don't stall. Drop it to fail closed per the dialog doctrine (orchestrator answers by hand). |
| `--reasoning-effort high` | Tier for owner/peer/reviewer lanes (also the CLI default; stated explicitly so tiering is visible in one place). Scouts override with `low`. |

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
