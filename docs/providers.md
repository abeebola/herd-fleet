# Provider roster

Lanes are provider-agnostic. `KIND_ARGS` in `bin/herd` maps a herdr agent
kind to the launch flags for that lane; anything herdr detects
(`herdr agent start --help` lists the kinds) can be rostered. The
orchestrator backend is itself selectable (`muse` or `pi`) at bootstrap;
the doctrine ships one neutral core plus per-backend notes, and lane
providers stay independent of that choice.

| Route | Status | Notes |
|---|---|---|
| `muse` (herdr kind `muse`) | **verified** | Live round-trip proven: spawn in pane, `herdr agent list` reports kind + state, `blocked` detected on muse's trust dialog. Flags: `--trust-workspace --disable-approval --disable-sandbox --reasoning-effort high` (the orchestrator `herd ops` upgrades effort to `xhigh`). Models: every muse lane and the orchestrator default to `muse-spark-1.3-contributor`; ledger `muse_model` (`herd set muse_model <id>`) overrides the built-in default and `--model` still wins (an explicit `muse-wonder-1.0` still pins `--contributor-mode on`; see `docs/muse-lanes.md`). |
| `claude` (herdr kind `claude`) | launch-verified (2026-11-20); full round-trip still needs claude auth | Spawn reaches `idle` with the model breadcrumb rendered (`Fable 5 with high effort`, so the baked `--model claude-fable-5` and `--effort high` are accepted by the installed CLI 2.1.92); `pretrust()` seeds `hasTrustDialogAccepted` for the lane cwd; the bypass-permissions startup warning is pre-accepted via launch-scoped `--settings` (no user files touched) — without it the agent starts `Blocked` on a Yes/No gate. Spawn-level `--model` replaces the baked default (replace-not-duplicate, same pattern muse uses; `--reasoning-effort` is rejected with a hint naming claude's `--effort`), and `--effort` replaces the baked default; codex's `-m` rides the same `--model` helper. Flags: `--model claude-fable-5 --effort high --permission-mode bypassPermissions --settings '{"skipDangerousModePermissionPrompt":true}'`. Live `herd send` delivers on the first attempt and `herd watch` correctly reports `idle-no-report`. Not yet load-bearing: this fleet has no claude credentials (`Not logged in · run /login`), so the lane parks at the login gate and no REPORT-END round-trip has completed here. Sandbox posture (P1-1): the installed CLI has no sandbox flag, so `bypassPermissions` stays and is account-level by design — the CLI's own warning says to use it only in a sandboxed container/VM with restricted internet access. |
| `codex` | inherited, unverified here | `KIND_ARGS` entry vendored from herdr-orchestrate; herdr detects it. Spawn-level `--model` now replaces the baked `-m` (unit-tested). Needs one live spawn + watch round-trip on this fleet before load-bearing use. |
| DeepSeek | **verified** (2026-10-08) | Via pi (built-in `deepseek` provider): `DEEPSEEK_API_KEY` env var, models `deepseek-flash` / `deepseek-v4-pro`. Live round-trip proven: `herdr agent start --kind pi` + prompt + settled `idle` wait + reply read from scrollback. Spawn form below. |
| GLM (via pi) | defaults supported; live verification pending | No native herdr GLM kind — GLM routes through the existing `pi` harness (`--model provider/id`, provider inferred from the prefix; pi's catalog lists `zai` / `zai-coding-cn` providers). Machine and per-project model defaults are supported (see "Model defaults" below), so a GLM orchestrator (`ops_model`) and GLM lanes (`pi_model`) need no per-launch `--model`. Not live-verified: the machine this shipped on has no `pi` installed and no z.ai key, so no GLM round-trip has run yet — confirm the exact model id in the pi catalog, set the defaults, then run one spawn/send/watch round-trip and move this row to verified. |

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

## Model defaults (machine-wide, overridable per project)

Pi model ids are opaque user-set strings (`provider/id`); herd pins no
GLM (or any pi) model id — confirm the exact id in the pi catalog on
the machine that runs pi. Two pi defaults exist, each settable
machine-wide and overridable per project:

- `pi_model` — the default model for pi lanes (`herd spawn --kind pi`).
- `ops_model` — the default model for the pi orchestrator (`herd ops --kind pi`).

Machine-wide (one file for the whole machine,
`$XDG_CONFIG_HOME/herd/config.json` or `~/.config/herd/config.json`,
written atomically with mode 0600; a missing or corrupt file reads as
empty and never blocks a launch):

```sh
herd config set pi_model <provider>/<model-id>    # confirm exact id in the pi catalog
herd config set ops_model <provider>/<model-id>
herd config get pi_model
herd config get ops_model
```

Per-project override (ledger top-level keys, same shape as `muse_model`):

```sh
herd set pi_model <provider>/<model-id>
herd set ops_model <provider>/<model-id>
```

Per-role defaults (project-only; role comes from the lane name at
spawn time — `impl-*`/`frontend-*` are implementers, `review-*`
(incl. `review-ui`) is the reviewer, any other name has no role):

```sh
herd set impl_model <id>
herd set review_model <id>
herd set impl_effort <tier>
herd set review_effort <tier>
```

Cascade order — an explicit `--model` always wins:

- pi spawn: explicit `--model` > new extras `--model` (after `--`)
  > reclaim-recorded lane model > role model > project `pi_model` >
  machine `pi_model` > none. A defaulted model is banner-verified
  and recorded as the lane's model exactly like an explicit one.
- pi ops: explicit `--model` > project `ops_model` > machine
  `ops_model` > ops-memory replay > none.
- any-kind spawn (role-aware): explicit `--model` > new extras
  `--model` > reclaim-recorded model > role model
  (`impl_model`/`review_model`) > provider project default
  (`muse_model` for muse, `pi_model` for pi; claude/codex fall
  through to their baked model) > machine `pi_model` (pi) /
  built-in muse default (muse). A role model replaces baked
  claude/codex models exactly like an explicit one; model ids stay
  opaque strings and the banner check remains the guard against a
  wrong-provider model. Effort cascade: explicit effort flag > new
  extras effort flag > reclaim-recorded effort > role effort
  (`impl_effort`/`review_effort`) > baked `KIND_ARGS` default,
  mapped per backend (muse `--reasoning-effort`, claude `--effort`,
  pi `--thinking`, codex replaces its baked
  `-c model_reasoning_effort=...` pair; effective model/effort pairs
  collapse baked + extras alias spellings to one native pair, never
  duplicated). `herd ops` is not a role: it keeps using
  `ops_model`/`muse_model` and its xhigh default, and role keys
  never apply to it.

`herd doctor` reports whether the machine and project pi defaults and
the four project role keys are configured (informational; it never
changes `ready`).

## Adding a provider

1. Confirm herdr detects it: `herdr agent start --help` (native kind) or
   decide the harness route (`--model`/`--provider`/base-URL override).
2. Work out trust + approval pre-seeding (the dialog doctrine: prevent at
   launch, else fail closed). For flag-based CLIs this is a `KIND_ARGS`
   entry; for trust-store CLIs it may need a `pretrust()` case.
3. Run one live round-trip: `herd spawn --kind <k>` → `herd send` →
   `herd watch`, and confirm the REPORT-END token surfaces.
4. Move the row to **verified** with the date and the flags used.
