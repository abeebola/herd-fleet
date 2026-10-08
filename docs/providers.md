# Provider roster

Lanes are provider-agnostic. `KIND_ARGS` in `bin/herd` maps a herdr agent
kind to the launch flags for that lane; anything herdr detects
(`herdr agent start --help` lists the kinds) can be rostered. The
orchestrator itself runs on `muse` in v1; lane providers are independent
of that choice.

| Route | Status | Notes |
|---|---|---|
| `muse` (herdr kind `muse`) | **verified** | Live round-trip proven: spawn in pane, `herdr agent list` reports kind + state, `blocked` detected on muse's trust dialog. Flags: `--trust-workspace --disable-approval --reasoning-effort high` (see `docs/muse-lanes.md`). |
| `claude` / `codex` / `pi` | inherited, unverified here | `KIND_ARGS` entries vendored from herdr-orchestrate; herdr detects all three. Needs one live spawn + watch round-trip on this fleet before load-bearing use. |
| DeepSeek | roadmap | No herdr kind of its own. Route candidates: a harness `--model`/`--provider` override (pi-style `provider/model` routing) or a base-URL override on a compatible CLI. Needs a spike: pick route, verify detection + trust/approval behavior, add roster entry. |
| GLM | roadmap | Same shape as DeepSeek: no herdr kind, needs a routing spike first. |

## Adding a provider

1. Confirm herdr detects it: `herdr agent start --help` (native kind) or
   decide the harness route (`--model`/`--provider`/base-URL override).
2. Work out trust + approval pre-seeding (the dialog doctrine: prevent at
   launch, else fail closed). For flag-based CLIs this is a `KIND_ARGS`
   entry; for trust-store CLIs it may need a `pretrust()` case.
3. Run one live round-trip: `herd spawn --kind <k>` → `herd send` →
   `herd watch`, and confirm the REPORT-END token surfaces.
4. Move the row to **verified** with the date and the flags used.
