# Provider roster

Lanes are provider-agnostic. `KIND_ARGS` in `bin/herd` maps a herdr agent
kind to the launch flags for that lane; anything herdr detects
(`herdr agent start --help` lists the kinds) can be rostered. The
orchestrator backend is itself selectable (`muse` or `pi`) at bootstrap;
the doctrine ships one neutral core plus per-backend notes, and lane
providers stay independent of that choice.

| Route | Status | Notes |
|---|---|---|
| `muse` (herdr kind `muse`) | **verified** | Live round-trip proven: spawn in pane, `herdr agent list` reports kind + state, `blocked` detected on muse's trust dialog. Flags: `--trust-workspace --disable-approval --disable-sandbox --reasoning-effort high`. Models: every muse lane and the orchestrator default to `muse-spark-1.3-contributor`; ledger `muse_model` (`herd set muse_model <id>`) overrides the built-in default and `--model` still wins (an explicit `muse-wonder-1.0` still pins `--contributor-mode on`; see `docs/muse-lanes.md`). |
| `claude` / `codex` / `pi` | inherited, unverified here | `KIND_ARGS` entries vendored from herdr-orchestrate; herdr detects all three. Needs one live spawn + watch round-trip on this fleet before load-bearing use. |
| DeepSeek | **verified** (2026-10-08) | Via pi (built-in `deepseek` provider): `DEEPSEEK_API_KEY` env var, models `deepseek-flash` / `deepseek-v4-pro`. Live round-trip proven: `herdr agent start --kind pi` + prompt + settled `idle` wait + reply read from scrollback. Spawn form below. |
| GLM | roadmap | Lead: pi's catalog lists `zai` / `zai-coding-cn` providers (likely the GLM route). Needs its own key + live round-trip. |

## Spawning DeepSeek lanes (verified)

```sh
npm install -g --ignore-scripts @earendil-works/pi-coding-agent
export DEEPSEEK_API_KEY=<key>   # or auth.json "key": "!security …" (keychain, see pi docs)
herd spawn <lane> --kind pi --model deepseek/deepseek-flash
```

`KIND_ARGS["pi"]` supplies `--approve --tui-mode regular`; the model
route rides spawn-level `--model` (provider inferred from the id prefix;
`--provider` can still ride extras after `--`). The key must be in the
lane pane's environment (server env or spawn target env) — it never goes
in this repo.

## Adding a provider

1. Confirm herdr detects it: `herdr agent start --help` (native kind) or
   decide the harness route (`--model`/`--provider`/base-URL override).
2. Work out trust + approval pre-seeding (the dialog doctrine: prevent at
   launch, else fail closed). For flag-based CLIs this is a `KIND_ARGS`
   entry; for trust-store CLIs it may need a `pretrust()` case.
3. Run one live round-trip: `herd spawn --kind <k>` → `herd send` →
   `herd watch`, and confirm the REPORT-END token surfaces.
4. Move the row to **verified** with the date and the flags used.
