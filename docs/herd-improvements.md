# herd — Improvement Backlog

Status: analysis only (2026-10-13). No behaviour changes are implied by this
document; each item is a separate, reviewable change.

Scope: `bin/herd` (1,531 lines), `bootstrap.sh`, `docs/`, `tests/`.
Method: full read of `bin/herd`, the test bodies, and both docs; findings
adversarially re-checked against source before inclusion. Line numbers refer
to the tree at the time of writing and will drift — treat them as anchors,
not exact addresses.

## Top finding

The ledger protocol is sound, but the highest-risk defects are race windows
*outside* it. Concurrent `spawn`, `send`, and `land` calls can duplicate,
overwrite, or resurrect lanes, because side effects happen unlocked and only
the final record is written under `mutate()`. The P0 items below close those
windows by adding reservations and compare-and-swap *inside* the existing
protocol, not by replacing it.

## What herd does well — keep

- **Ledger integrity** (`bin/herd:150-160`, `140-147`): `mutate()` performs a
  flock-guarded read-modify-write; `save()` does write-tmp + fsync +
  `os.replace`, so `ledger.json` cannot be torn by concurrent processes.
  `_refuse_new_home_ledger()` (`108-113`) refuses a home-dir ledger.
- **Error contract** (`bin/herd:68-70`): `die()` always emits
  `{ok: false, error, ...}` JSON to stderr with a distinct exit code
  (2 = agent gone/usage, 3 = dialog/conflict, 4 = gate/timeout/superseded),
  so callers branch on codes, never on prose.
- **Server lifecycle** (`bin/herd:171-216`): `ensure_server()` fails open on
  errors other than `server_not_running` and never boots a redundant server;
  purely local verbs (`set`/`triage`/`land`) correctly skip it.
- **Spawn adoption safety** (`bin/herd:718-741`): adoption verifies
  same-pane / in-project / own-worktree identity before adopting a live name,
  and only preserves `ours` for the very pane herd created — a rebound name
  is never closable.
- **Watch correctness** (`bin/herd:1136-1162`, `312-356`): `mark()`/`finish()`
  claim `watched_token`/`nudged_token` atomically inside `mutate()` and die
  `superseded` (exit 4) when the token has moved on; `session_report()`
  recovers pi reports lost to compaction redraw from the session jsonl.
- **Pretrust hardening** (`bin/herd:471-537`): `_config_lock` plus
  stat-gated `_install()` with retries; corrupt/foreign config layouts are
  refused, not rewritten.
- **Land/close gates** (`bin/herd:1391-1407`, `1447-1469`): non-landable
  states, dirty lane worktrees, and dirty project trees are refused;
  non-owned tabs and unsettled agents are refused without `--force`;
  `closed` is terminal in `cmd_set` (`1308-1309`).
- **Dialog doctrine**: prevent dialogs at launch, otherwise fail closed with
  exit 3 and never answer them (`deliver()` `389-391`; watch `1258-1268`).

## P0 — fix before load-bearing multi-lane use

- [ ] **P0-1 Spawn race** (`bin/herd:716-809`, effort M)
  The live-agent check (717), tab/worktree creation (754), agent start and
  35 s model verify (765-801) all run outside the ledger lock; the record is
  only written at line 809. Two concurrent `herd spawn <same-lane>` create
  duplicate tabs/worktrees/agents and orphan one.
  Change: reserve the lane inside `mutate()` first (`state=spawning` plus a
  unique attempt id), perform side effects, then CAS-complete under lock,
  cleaning up only the caller's own attempt on failure.
  Test: two concurrent spawns of one lane yield exactly one tab/agent/record.

- [ ] **P0-2 Send token regression** (`bin/herd:1037-1046`, `993-999`, effort M)
  `deliver()` runs unlocked for seconds, then `fin()`/`fin_refocus()`
  unconditionally assign `r[token] = tok`; a slower earlier send overwrites a
  newer send's token, so `watch` tracks the wrong prompt.
  Change: stamp token + monotonic `send_seq` inside `mutate()` before
  `deliver()`; make finalisation a CAS that only applies if the sequence is
  still current, otherwise report `superseded`.
  Test: overlapping sends — the watch token must match the later send.

- [ ] **P0-3 Land TOCTOU** (`bin/herd:1362-1420`, effort M)
  Gate/dirty/base checks read an unlocked `load()` (1362-1407), `git merge
  --no-ff` runs unlocked (1409), then `mutate` at 1420 blindly sets
  `state=done` — resurrecting a lane closed or re-purposed during the merge.
  Change: re-validate state/base/branch inside `mutate()` immediately before
  merging (land-in-progress marker); finalise with a CAS on the pre-merge
  state.
  Test: closing a lane mid-merge must not resurrect it to `done`.

- [ ] **P0-4 `dirty_paths` fails open** (`bin/herd:87-105`, effort S)
  The `git status` return code is never checked (only stdout parsed at 90),
  so a failing git (bad cwd, corrupt repo) yields empty lists and
  `land` (1396/1405) / `close` (1457) treat the tree as clean and merge or
  force-remove.
  Change: `die()` on `returncode != 0`, surfacing stderr.
  Test: run `land`/`close` from a non-repo cwd; expect refusal, not success.

- [ ] **P0-5 Unvalidated `herd set` is the whole land gate**
  (`bin/herd:1298-1311` + `1408-1409`, effort M)
  `cmd_set` writes any key (`rec[k] = v` at 1310, including `state`,
  `branch`, `base`, `cwd`) with no validation, so any same-UID process or
  lane can set `state=reviewed` and rewrite `branch`; `cmd_land` then merges
  `rec[branch]` with no `lane/` prefix or leading-dash check.
  Change: validate `branch == lane/<lane>`, reject leading `-`, restrict
  writable keys per lane state, and require a review attestation the lane
  cannot self-issue.
  Test: `herd set <lane> state=reviewed branch=main` must be refused.

- [ ] **P0-6 Pretrust overreach** (`bin/herd:475-527` + `703`, effort M)
  `pretrust()` permanently writes `trust_level=trusted` to
  `~/.codex/config.toml` (496-497) and `hasTrustDialogAccepted` to
  `~/.claude.json` (527) for `realpath(cwd)` with no project containment
  check; spawn cwd (703) may be absolute and outside the project, and trust
  is never revoked on close.
  Change: only pretrust `cwd == PROJECT` or its worktrees; warn/confirm
  otherwise; record seeded entries and offer revocation on `close`.
  Test: spawn with `--cwd` outside the project must not mutate global
  configs.

- [ ] **P0-7 Identifier traversal** (`bin/herd:656`, `590`, `593`, `713`,
  `1013`, effort S)
  Lane and `--profile` names are unsanitised and interpolated into the branch
  `lane/<lane>` (590), worktree paths (593), `brief-<lane>.md` (1013), and
  `~/.pi/agent-<profile>` (713); `../` sequences escape the intended roots,
  and a crafted profile can point `PI_CODING_AGENT_DIR` at an arbitrary
  config directory.
  Change: validate lane/profile against `^[A-Za-z0-9][A-Za-z0-9._-]*$`,
  reject `/` and `..`, and realpath-check constructed paths stay under
  their roots.
  Test: `herd spawn '../x' --kind muse` and `--profile ../../etc` refused.

## P1 — correctness, containment, contract

- [ ] **P1-1 Sandbox posture is account-level** (`bin/herd:35`, `38`, effort M)
  Muse lanes run `--disable-approval --disable-sandbox`; claude lanes run
  `--permission-mode bypassPermissions` with no sandbox flag, while
  `docs/providers.md:13` marks claude/codex/pi inherited/unverified. The muse
  rationale is documented (`docs/muse-lanes.md:8-9`, `bin/herd:31-34`), so
  this is a deliberate tradeoff — but prompt-injected lane code has full
  account access.
  Change: require `--worktree` for muse by default; add an explicit
  `--unsafe-no-sandbox` opt-in; verify a claude sandbox equivalent live or
  drop to a sandboxed mode; document residual risk as account-level.
  Do NOT simply re-enable the sandbox (see "What not to change").

- [ ] **P1-2 Extras override containment** (`bin/herd:747`, `928`, effort M)
  Arguments after `--` are appended verbatim to `KIND_ARGS`, so any caller
  can override baked containment (e.g. codex `-s danger-full-access`).
  Change: allowlist extras; reject sandbox/approval-relaxing flags unless an
  explicit unsafe flag is given; log the effective `kargs` to the ledger.

- [ ] **P1-3 Unvalidated `--kind`** (`bin/herd:747`, `918`, effort S)
  `KIND_ARGS.get(kind, [])` silently yields no flags/pretrust for typos or
  unrostered kinds, failing later inside herdr with an opaque error.
  Change: validate `kind` against `KIND_ARGS` in `cmd_spawn`/`cmd_ops` and
  die with a JSON error listing rostered kinds.

- [ ] **P1-4 `--model` is inconsistent per kind** (`bin/herd:684-700`, effort M)
  Only pi accepts spawn-level `--model` (684); claude silently discards it as
  a duplicate of the baked `--model claude-fable-5` (692-698); muse/codex die
  `unknown arg` (700; codex's flag is `-m`). There is currently no
  first-class way to choose a muse lane's model other than an extras
  passthrough after `--` (e.g. `-- --model muse-wonder-1.0-contributor`),
  whose effect is invisible in the `/models` picker.
  Change: make `--model` a uniform per-kind override that replaces the baked
  flag; for kinds that cannot honour it, reject it with a kind-specific
  hint. Document the behaviour in `docs/providers.md`.
  Test: one test per kind asserting the effective launch model.
  **Partially done (2026-10-19):** muse now honours `--model` in both
  `spawn` and `ops`, with role defaults (orchestrator/reviewers
  `muse-wonder-1.0` + `--contributor-mode on`; implementing lanes
  `muse-spark-1.3-contributor`) and a `--reasoning-effort` override for
  muse. Remaining: claude/codex uniformity.

- [ ] **P1-5 `herd ops` argument-order and doctrine gaps**
  (`bin/herd:895`, `919-927`, effort S)
  The `--model` gate checks the current kind (default muse) before `--kind`
  is parsed, so `herd ops --model X --kind pi` wrongly dies as pi-only.
  Separately, doctrine is loaded only for muse (first prompt, 919-920) and
  pi (`--skill`, 921-927); claude/codex ops panes start with no skill and no
  warning.
  Change: pre-scan `--kind` (as `cmd_spawn:658-664` already does) before the
  `--model` gate; die or warn for kinds without a doctrine path.
  Test: reversed-argument-order regression test.

- [ ] **P1-6 `herd send` strictness** (`bin/herd:959-973`, effort S)
  Every unrecognised token becomes prompt text (`else: src = a`), so a
  mistyped `--fiel` sends the flag itself as the brief and overwrites prior
  positionals.
  Change: die `unknown arg` on dash-prefixed tokens, require exactly one
  prompt source, and bounds-check `--file`/`--state` values.

- [ ] **P1-7 Watch nudge suppression** (`bin/herd:1171-1180`, effort S)
  `nudge()` claims `nudged_token` in the ledger before `deliver()` runs, so
  if all delivery attempts are eaten the lane is never nudged again for that
  token and stalls until timeout.
  Change: claim `nudged_token` only after `deliver()` returns True; keep a
  local retry counter/backoff on failure.

- [ ] **P1-8 Land conflict double-encoding** (`bin/herd:1416-1418`, effort S)
  `die(json.dumps({conflict...}), 3)` makes `die()` wrap pre-serialised JSON
  as its `error` string, so callers cannot read the `conflict`/`files`
  fields despite exit 3.
  Change: `die("merge conflict", 3, conflict=True, lane=lane, branch=br,
  files=files)`.
  Test: conflict output parses as JSON with addressable `files`.

- [ ] **P1-9 Close stale snapshot** (`bin/herd:1445-1486`, effort M)
  The record is loaded unlocked, liveness is checked by agent name only
  (never `pane_id == rec[pane]`), and teardown uses a stale tab/workspace —
  a rebound/replacement agent or a concurrent close yields wrong teardown
  or a spurious `agent_gone` exit 2.
  Change: re-load and verify pane/tab/workspace identity inside `mutate()`
  when stamping `closing` with an attempt id; a second concurrent close
  observes `closing`/`closed` as already-closed.

## P2 — robustness, tests, docs

- [ ] **P2-1 Missing-argument tracebacks** (`bin/herd:656`, `959`, `965`,
  `1300`, `1316`, `1361`, `1442`, `1517`, effort S)
  Several verbs index `argv` unchecked and crash with a bare `IndexError`
  (exit 1, no JSON) instead of the `die()` envelope — verified for
  `spawn|send|close|land|set` with no arguments.
  Change: central per-command arity guard dying JSON usage with exit 2.
  Test: empty/truncated argv for every verb.

- [ ] **P2-2 Untested dispatch** (`bin/herd:1516-1531`, `540-549`, effort M)
  `cmd_notify`, the `osascript` fallback in `notify()`, and the
  `CMDS`/`__main__` routing (usage exit 2) have zero test callers; notify is
  only mocked away in watch tests.
  Change: `HerdBase` tests for shown/fallback and `--body`/`--sound`
  parsing; subprocess tests for no-arg/unknown-verb exit 2 and per-verb
  routing.

- [ ] **P2-3 Coverage skew** (`bin/herd:1283-1315`, effort M)
  `cmd_status` has one test call, `cmd_triage` one (promote only), `cmd_set`
  only ship-mode and closed cases.
  Change: add status DEAD/live rows; triage backlog/unknown-severity/
  no-backlog cases; `set` unknown-lane and kv-parsing tests.

- [ ] **P2-4 Duplicated hand-rolled parsers** (`bin/herd:670`, `885`, `962`,
  `1069`, `1317`, `1443`, `1518`, effort M)
  Five while-loop parsers plus `argv.index` / `in argv` idioms, with
  divergent unknown-arg and missing-value errors.
  Change: extract one spec-driven parser preserving `die()` JSON text and
  exit codes; migrate verb by verb (behaviour-preserving; separate from the
  P0 fixes).

- [ ] **P2-5 Single-module structure** (`bin/herd:15`, effort L)
  One 1,531-line module with import-time globals
  (`PROJECT`/`HERD_DIR`/`LEDGER`) forces tests to reload the module and
  setattr globals.
  Change: split ledger / herdr client / pretrust / watch behind a thin
  `bin/herd` shim (or inject a config object), keeping function names as
  re-exports. Land behavioural fixes first (see "What not to change").

- [ ] **P2-6 Test harness hermeticity**
  (`tests/test_worktree_profile_and_land.py:33`, effort M)
  `HerdBase` lives in a test module imported by six test files, there is no
  `conftest.py`, and its default herdr delegates to the real binary
  (special-casing only `server_not_running`), so the suite depends on host
  herdr state; there is no coverage configuration.
  Change: move `HerdBase`/`load_herd`/fakes to `tests/conftest.py` or a
  helpers module; default to a hermetic fake herdr with an opt-in live mode
  via env var; add pytest-cov configuration.

- [ ] **P2-7 Token and prompt hygiene** (`bin/herd:984`, `1007`, `1013`,
  `379`, effort M)
  Report tokens are `secrets.token_hex(3)` (24 bits), persisted in plaintext
  in the ledger and briefs at default permissions; prompts travel as herdr
  argv, visible in `ps`.
  Change: `token_hex(16)`; create `.herd/`, briefs, and the ledger with
  0600; pass prompts via stdin/fd where herdr supports it.

- [ ] **P2-8 Unverified remote installers** (`bootstrap.sh:15`, `41`, `163`,
  effort M)
  `curl | bash` for muse, `curl | sh` for uv and herdr, plus an unpinned
  `npm -g` install of pi; `HERD_FLEET_NO_INSTALL` is opt-out only.
  Change: pin versions, verify SHA-256/signature before executing
  installers, prefer package-manager paths, and warn before any
  `curl | sh`.

- [ ] **P2-9 Provider roster drift** (`docs/providers.md:13-14`,
  `bin/herd:37`, `39`, effort S)
  The roster table omits the pinned defaults users actually get
  (`claude-fable-5`, `gpt-6-astra`) and marks pi inherited/unverified while
  the next row verifies the pi/DeepSeek route.
  Change: list baked model/effort per kind; mark pi verified-via-DeepSeek
  with the generic-pi caveat.

## Quick wins (all S, no design change)

Do these first or alongside P0; each is independent:

1. `dirty_paths` return-code guard (P0-4) — one guard closes a fail-open
   merge path.
2. Land conflict `die()` kwargs (P1-8) — one line.
3. `--kind` validation with a roster-listing error (P1-3).
4. Per-command arity guard (P2-1) — also fixes the verified `IndexError`
   tracebacks.
5. Lane/profile regex + realpath containment (P0-7).
6. Provider doc correction (P2-9) — docs only.

## Suggested implementation order

1. Quick wins (above) — small, independent, immediately safer.
2. P0-1 → P0-2 → P0-3 — the concurrency core, in that order: reservation
   (spawn), CAS tokens (send), CAS finalisation (land). P0-4…P0-7 in
   parallel with these.
3. P1 items, starting with P1-4 (`--model` uniformity) and P1-5 (`ops`
   parsing), which affect every new lane.
4. P2-2/P2-3/P2-6 test work before P2-4/P2-5 refactors, so the refactors
   have a safety net.
5. P2-4, then P2-5, last and separately.

## What not to change

- **Do not remove `--disable-sandbox`/`--disable-approval` from muse
  `KIND_ARGS`** (`bin/herd:35`) without a proven replacement:
  `docs/muse-lanes.md:9` and the note at `bin/herd:31-34` record that the
  daemon socket sits outside any sandbox, so a sandboxed agent fails every
  herd/herdr call with no escalation path (observed live). The fix is
  worktree-by-default plus an explicit opt-in (P1-1), not silently
  re-enabling the sandbox.
- **Do not weaken the fail-closed dialog doctrine**: `deliver()` exit-3 on
  blocked (`389-391`), watch never answering dialogs (`1258-1268`), and
  pretrust refusing corrupt stores (`488-492`, `517-518`) are load-bearing
  safety behaviour.
- **Do not replace `mutate()`'s flock + tmp/fsync/replace ledger protocol or
  `die()`'s JSON envelope and exit-code taxonomy** (2/3/4 semantics): every
  verb and the existing test suite depend on them. The P0 fixes add CAS and
  reservation inside this protocol.
- **Do not drop `session_report()`'s pi jsonl fallback** (`312-356`) or the
  adoption identity check (`725-731`): both encode observed platform
  behaviour (compaction redraw, name rebinding) that pane reads alone
  cannot recover.
- **Do not combine the module split (P2-5) or parser unification (P2-4) with
  the P0 concurrency fixes** in one change — land behavioural fixes on the
  current structure first so regressions stay attributable.

## Verification baseline

Before and after each item, from the repo root:

```sh
python3 -m pytest tests/ -q
```

The suite stood at 205 tests at the time of writing. Concurrency items
(P0-1…P0-3, P1-9) additionally need a two-process reproduction (two
simultaneous `herd` invocations against a scratch project) — a
single-process unit test cannot demonstrate the race is closed.

## Bugs
- [minor] docs/browser.md:20 — Port paragraph says 'each picks the next free port from 9222 up' but omits the implemented upper bound: bin/herd BROWSER_PORT_FIRST=9222 / BROWSER_PORT_LAST=9331 and browser_alloc_port scans only 9222-9331.
- [nit] bin/herd:2619 — Ledger record writes a 'started' timestamp that no reader (list output, stop, sweep) consumes.
- [nit] bin/herd:2519 — browser_launch_chrome opens the per-instance log file before the macOS open -g / Popen branch, so a failed launch leaves an empty log file behind.
- [nit] bin/herd:2570 — --headed is a near-no-op (headed is already the default); its only effect is the --headed+--headless conflict error.
- [minor] docs/browser.md:83 — Linux headed path (takes focus, use --headless for background runs) is docs-only: no platform-forced unit test and no live Linux run; macOS open -g path was verified live.
- [minor] docs/browser.md:33 — Live repro proved CDP /json/version + ledger/ps match but never executed the documented connectOverCDP snippet to drive a page (title round-trip).
- [minor] bin/herd:2428 — Captain-Chrome safety (browser_pid_owns_profile pid+cmdline gate, fail-closed exit-4 refusal) rests on stubbed reused-PID/unrecorded-PID unit tests; the live env had no captain Chrome to refuse against.
- [nit] bin/herd:2505 — Popen/headless launch, /proc-vs-ps cmdline fallback, and HERD_CHROME_BINARY/HERD_CHROME_APP overrides are stubbed in tests and absent from the live repro (macOS open -g only).
- [major] skills/herdr-fleet/SKILL.md:219 — `already-reported → consume the report already in the ledger/pane and route it` omits that this reason is only reachable with `watch --resume` (`if resume and watch["consumed"]`, bin/herd:1863; base doctrine: `a re-watch with nothing pending waits instead of matching stale pane output; --resume ... turns an already-consumed token into success`). The re-arm rule says `re-attaching a watch` with no `--resume`, so an orchestrator following it literally re-arms with a plain watch that hangs to timeout instead of returning `already-reported`.
- [major] skills/herdr-fleet/SKILL.md:237 — `Owner lanes report per slice / milestone (progress note + pane movement) ... so `advanced` stays true and the orchestrator is woken per unit of progress` conflates two mechanisms: pane movement only sets `moved` (feeds the timeout `advanced` flag and routes parked lanes to `idle-no-report` instead of the nudge path) — it never completes a single-use-token watch, which returns only on sentinel/findings-file/closed/dialog/agent-gone/timeout. Tokenless chatter leaves the orchestrator stalled to timeout exactly as before. `Briefs must require this cadence` is unenforceable (no template field or location named).
- [minor] skills/herdr-fleet/SKILL.md:219 — The `idle-no-report → read the pane and refocus-or-resend now` and `timeout without advanced → escalate, never loop` bullets carry no `--no-nudge` exemption, while `bin/herd` `--no-nudge ... never nudges and never reports idle-no-report` (help text; `test_no_nudge_flag_never_nudges` expects plain `timeout`) and base doctrine says such lanes `idle on their own sub-lanes by design`. A by-design-idle pseudo-orchestrator lane times out with `advanced:false` by routine, and the new table tells the orchestrator to escalate/refocus it. (Inherited from base text, but the new transition table is the right place to close it.)
- [minor] skills/herdr-fleet/SKILL.md:241 — `a resume note (lane, state, next action) the next session can rebuild from` names no location, format, or verb — ledger (`herd set task=`), a `.herd/` file, or the pane are all plausible and none is specified, so two orchestrators will write two different things and the next session cannot rely on finding it.
- [minor] skills/herdr-fleet/SKILL.md:209 — `a watch that timed out, exited, or was otherwise orphaned leaves its lane reported-but-unconsumed` misdescribes timeout: a timeout (exit 4, reason `timeout`) normally means no token was ever observed — the lane may still be working — whereas reported-but-unconsumed is specifically the orphaned-after-report case the brief diagnoses (`completion sat in a dead watch buffer`).
- [nit] skills/herdr-fleet/SKILL.md:209 — The inserted block separates the `idle-no-report` definition (lines 205-208) from its continuation ``--no-nudge` lanes never emit it. On exit 3, ...`` (line 249) by ~40 lines, leaving the pronoun `it` dangling adjacent to the unrelated supervisor-verb bullet.
- [nit] skills/herdr-fleet/SKILL.md:219 — `timeout without advanced:true → escalate (self-notify)` reads as an instruction to notify, but every escalation exit already self-notifies inside `herd watch` (`notify()` precedes the timeout, `idle-no-report`, dialog, and agent-gone exits). The orchestrator re-running `herd notify` double-pages.
- [major] docs/releases.md:54 — The one-command rollback runs the currently installed (possibly broken) bootstrap.sh, whose arg-parsing/pin/re-exec preamble (bootstrap.sh lines 1-174) must work before anything is fixed. If the breakage is in that preamble, the rollback cannot start and docs/releases.md offers no fallback, against the brief's acceptance that rollback "must work from a machine whose current install is broken, assuming only git + network". Rollback of a broken bin/herd or skill does work (pin precedes install steps and re-execs the pinned tree), so the gap is exactly bootstrap-itself breakage.
- [minor] bootstrap.sh:276 — `write_version_file` runs at the top of step 4/4 before the skill install/link. If the skill install then fails (e.g. `muse login` needed), skills/herdr-fleet/VERSION already claims the new tag while the installed doctrine is still the old one, so `herd version` misreports until a retry succeeds.
- [minor] bin/herd:2268 — In `cmd_version`, when ops_skill_dir() is None (SKILL.md missing next to herd) the function prints "unknown" without trying git (bin/herd lines 2266-2276: the _git_version fallback sits inside `if skill is not None`), breaking the specified VERSION-file → git → unknown chain even though the root is derivable from __file__ and git may know the version.
- [minor] docs/releases.md:71 — "It never touches live lanes or ledgers" overstates: rollback replaces bin/herd in place via `git checkout` while live lanes in other checkouts invoke that same file through the shared ~/.local/bin/herd symlink (bootstrap.sh step 3/4), so in-flight `herd` invocations change versions mid-milestone. The ledger half of the claim is true (other checkouts' .herd/ledger.json files are untouched).
- [minor] bin/herd:1637 — Adopting an already-live pi ops agent calls remember_launch() with the cascade-resolved default model, overwriting ops-memory claiming that model was the effective launch although the adopted agent never launched with it (verified by probe: memory becomes machine ops_model for a manually started agent). If defaults are later removed, replay launches a model the previous agent never ran.
- [nit] skills/herdr-fleet/SKILL.md:123 — Skill doc gives only ~/.config/herd/config.json for herd config, omitting the $XDG_CONFIG_HOME/herd/config.json location that machine_config_path (bin/herd line 381) and docs/providers.md lines 42-44 correctly describe. On an XDG machine the skill sends the reader to the wrong file.
- [minor] bin/herd:1743 — Extras --model precedence is opposite across the two pi paths after the fix: spawn suppresses the default when extras carry --model (line 1227, extras win), but ops appends the resolved project/machine default after extras (line 1744, default wins), pinned by test_ops_resolved_model_rides_after_extras. The same user input (herd ops|spawn --kind pi -- --model prov/x with a default configured) launches different models on the two paths, and on ops the explicit extras model silently loses to a default, against the spec's explicit-wins cascade. Ops is internally consistent now (verified/remembered match the launched model), so this is a precedence inconsistency, not a mismatch.
- [nit] bin/herd:459 — Validation rejects all-blank and dash-leading ids but stores values with leading/trailing whitespace verbatim: herd config set pi_model ' prov/x' exits 0 and later launches pi with --model ' prov/x' (verified by probe). Same gap in cmd_set pi_model/ops_model, and _clean_model (line 398) also accepts a whitespace-only hand-edited ledger/machine value despite set-side rejection.
- [nit] bin/herd:1168 — On the adopt path an extras --model suppresses the whole cascade fill, and adopt() only writes rec['model'] when spawn_model is not None, so a corrupt recorded model (123 or '') survives adopt untouched in the ledger. It is cleaned later at reclaim (line 1216), so impact is a stale bad value between adopt and reclaim rather than a bad launch.
- [nit] bin/herd:1891 — New briefs are written with open(brief, "w") under the process umask (typically 0644) and only chmodded 0600 after close, so full prompt text is briefly world-readable and stays 0644 if the process stops between write and chmod. Final mode is 0600 (test_sec_audit passes), but the ordering carried over from the flat path into .herd/briefs/ leaves the exposure window. The briefs/ directory itself is also created with default mode.
