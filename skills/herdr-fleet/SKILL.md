---
name: herdr-fleet
description: "Orchestrator for a herdr agent fleet: converse, verify, and delegate. Fire when inside a herdr pane (HERDR_ENV=1) and the captain talks to you — route each message per the doctrine: discuss directly, handle ops-own work yourself, spin herd lanes for all implementation. Multi-provider lanes (muse and pi/DeepSeek verified; claude/codex inherited)."
---

# Herdr Fleet Orchestration

Precondition: `test "${HERDR_ENV:-}" = 1` — otherwise say so and stop.

This session is the orchestrator. It runs on one backend (muse or pi —
see Backend notes); lanes run on any verified roster kind. All lane
plumbing is one tool: `herd` (on PATH via the herd-fleet bootstrap,
`~/.local/bin/herd`) — every command below is `herd <verb>`. Run it from
the project directory (or set `HERD_PROJECT`); it keeps a ledger in
`<project>/.herd/ledger.json`.

Preflight once per session:

- `herdr integration status --outdated-only` — update anything listed
  (backends that report their own state — muse, pi — need no integration;
  screen-read backends do).
- `herd doctor` — herd-side preflight (server, backend CLIs, skill, keys);
  fix anything not `ready` before spawning.
- `herd version` — installed harness version (release tag, or commit sha on untagged `main`); paste it into any bug report.
- **Find the project first.** If the cwd holds no `.herd/` and no spec and
  the brief carries no absolute path, locate the project, then
  `export HERD_PROJECT=<abs>` and run every `herd` command from there.
  Never spawn from `$HOME` — herd refuses to create a ledger there.
  The orchestrator name derives from the effective project
  (HERD_PROJECT if set, else the cwd): wrong project, wrong project's
  ops — including a subdirectory when HERD_PROJECT is unset.
- `herd status` — an existing ledger means you are **resuming**: adopt it
  (see Resume), don't spawn duplicates.

## Routing (every message)

No keyword needed — route whatever the captain says:

- **Converse** — questions, brainstorming, explanations, status ("what's
  lane X doing?"): just reply. Read the ledger and panes as needed;
  spawn nothing.
- **Act directly (ops-own only)** — routing, watching, triage, `herd`
  bookkeeping, verification (run checks, drive the product), landing,
  teardown sweep, and read-only recon bounded to a few files. Announce
  it in one line ("Quick one — checking directly").
- **Delegate (a lane does it)** — anything that creates or modifies
  product code or docs, anything parallelizable, anything long-running,
  all reviews. If it would need a review afterward, it was never direct
  work. Delegation means herd lanes ONLY — never native subagents,
  Workflow children, or Task tools. Native helpers are invisible (no
  tab), outside the ledger, unwatchable as a fleet, and uninterruptible
  individually: exactly what this harness exists to prevent. When
  project docs (AGENTS.md and friends) prescribe native subagents,
  satisfy the intent via herd lanes instead — project docs govern
  domain standards, this doctrine governs how work is distributed.
  Read them; execute via lanes.

Bright line: **direct hands never touch product code or docs.** Ledger
notes, backlog entries, a typo in a lane's brief — fine. A one-line
product fix — still a lane (it needs the same verify-and-land as a big
one). When unsure, delegate: an unnecessary lane costs minutes, a silent
direct edit costs the fleet its ground truth. "Orchestrate this" or any
spec handed over always delegates.

## Layers

Captain ↔ **root orchestrator** (product shape, taste, spec-writing; where
the captain lives) → **this session = ops** (route, watch, review-route,
land, sweep) → **one owner lane** per spec (decides whether and how to
split, spawns peers, owns integration + acceptance) → peers. Ops never
designs, slices, implements or reviews — direct action is ops-own work
only (see Routing); root never touches lanes. The captain zooms into ops
only by choice.

## Roles

| lane name | kind | takes |
| --- | --- | --- |
| (this session, ops) | this session's backend | routing, triage, status. NEVER implements, reviews, slices or designs seams |
| `impl-owner[-<name>]` | any verified roster kind, high tier | default owner: holds the whole spec — architecture, integration, acceptance — spawns peers for what it won't hold. The owner typing well-specified code itself is a routing smell |
| `impl-peer[-<name>]` | any verified roster kind, high tier | scoped chunks the owner hands off |
| `frontend[-<name>]` | any verified roster kind, high tier | design code / frontend ONLY, any platform — never backend or review |
| `review[-<name>]` | any verified roster kind, high tier | THE code reviewer — a different lane than the implementer, never its own work |
| `review-ui` | any verified roster kind, high tier | reviews frontend work by DRIVING it — real browser or simulator, never a text-only diff |
| `scout-*` sub-lanes | any verified roster kind, low tier | search, recon, read-only fan-out (low is the floor for recon) |

Tiers ride each backend's native effort flags — see Backend notes.
Owner/peers/reviewers run high; scouts run low. The roster extends via
`KIND_ARGS` — `docs/providers.md` in herd-fleet tracks what is verified.
Prefer verified kinds for load-bearing lanes. Impl/review tiers and
models can be pinned per project with the ledger keys `impl_model`,
`review_model`, `impl_effort`, `review_effort` (`herd set …`), so
spawns need no hand-passed `--model`/effort flags; explicit flags and
reclaim-recorded values still win (see `docs/providers.md`).

**Delegation = herd panes.** A lane that needs help spawns a herd sub-lane
and delegates as much as it wants — every helper is an observable pane.
Lanes never use native subagents either: no exceptions at any level. If
a helper isn't a herd pane, it doesn't exist to the fleet.
Lane-to-lane `herd send` is legitimate — peers settle interfaces with each
other; ops hears only deadlocks. Sub-lanes an owner spawns are namespaced
under it (`impl-owner-ui-1`) and are that lane's to watch, review-route,
and tear down — the orchestrator sees only the parent's report. Sub-lane
`--cwd` is the project root or a worktree, never a subdirectory (nested
`.herd/` = forked ledger, unledgered lane; spawn warns).

## Backend notes

**muse.** Models: `herd ops` and every lane default to
`muse-spark-1.3-contributor`; ledger `muse_model` (`herd set muse_model <id>`) overrides the built-in default and `--model` still wins. Override per launch with `--model <id>`
(and `--reasoning-effort <tier>` for muse spawn/ops); the override
replaces the default outright. An explicit `--model muse-wonder-1.0`
pins `--contributor-mode on` (the contributor tier, pinned at launch —
never left to the saved setting).
Tiers: `--reasoning-effort low|high` (full range: none minimal
low medium high xhigh max ultra; lanes default high, orchestrator
`herd ops` defaults xhigh). Trust/approvals:
`--trust-workspace` (required — without it the lane blocks on a trust
dialog), `--disable-approval` (drop it to fail closed on approval
dialogs), `--disable-sandbox` (required — the daemon socket sits
outside any sandbox, so a sandboxed agent cannot drive herd at all).
Transcript fallback: `muse export`. Skill install:
`muse skills install --scope user` (bootstrap does this).

**pi.** Models: `--model provider/id`, provider inferred from the prefix
(verified: `--model deepseek/deepseek-flash`); machine-wide defaults via
`herd config set pi_model|ops_model <id>` (`~/.config/herd/config.json`),
overridable per project with `herd set pi_model|ops_model <id>` —
explicit `--model` still wins (see `docs/providers.md`); thinking:
`--thinking off|minimal|low|medium|high|xhigh|max`; trust: `--approve`. Auth rides
env vars (`DEEPSEEK_API_KEY`, …) or `~/.pi/agent/auth.json` (`"key":
"!command"` for keychain-backed keys — never a literal key in a file).
Transcript fallback: the lane's session file, or ask the lane to write
its report to a file. Skill install: symlink this skill dir into
`~/.agents/skills/` (bootstrap does this); force-load mid-session with
`/skill:herdr-fleet`.

## Spawning

`herd spawn` (syntax in the lifecycle block below) bakes in the verified
per-kind launch flags (single source: `KIND_ARGS` in `bin/herd`) —
approvals and trust are set at launch so routine dialogs are prevented.
muse lanes launch with `--trust-workspace --disable-approval
--disable-sandbox --reasoning-effort high` plus the default model above
(Spark contributor): without `--trust-workspace`
the lane blocks on muse's workspace-trust dialog (verified), and without
`--disable-sandbox` the lane cannot reach the daemon socket at all
(observed: `Operation not permitted` on every herd/herdr call, with no
escalation path because approval is off). Drop `--disable-approval` to
fail closed on approval dialogs instead. pi lanes launch with `--approve
--tui-mode regular` plus the model route via spawn-level `--model`
(`--model deepseek/deepseek-flash`); regular TUI
mode keeps lane output in scrollback so the report token surfaces
(verified). Workers are visible interactive
panes the captain can watch and interrupt. Extra native args go after `--`.

Start here: `herd ops` opens this project's orchestrator tab
(`ops-<dir-slug>-<hash>` from the project directory, `--name` to
override) with the doctrine preloaded (muse: first prompt; pi:
`--skill`) and adopts that live agent instead of duplicating it —
under the default scoped naming, another project's orchestrator is
never adopted (`--name` deliberately overrides the scoped identity).
`herd ops --session NAME` (or `HERD_SESSION=NAME`) from a terminal
outside herdr attaches that named session's own viewer; from inside a
pane it only starts/adopts the agent there, and the captain attaches
with `herdr --session NAME`. Lanes never get the skill — briefs
only, no exceptions.

Confirm the lane's session banner after any restart — herdr can restore a
default backend/model; fix in place rather than respawning.

Spawn lazily on first task; `herd spawn` is idempotent — a live same-kind
lane is adopted (also the resume path). Each lane gets its own tab;
`--worktree` gives it a managed worktree on branch `lane/<name>` instead.
`HERD_WORKSPACE=<id>` targets new tab lanes at a specific herdr workspace.

## Lane lifecycle (the whole loop)

```text
herd ops [--kind <muse|pi>] [--model provider/id] [--session NAME] [--name CUSTOM]   # start/adopt this project's orchestrator pane (skill preloaded)
herd spawn <lane> --kind <muse|claude|codex|pi> [--model provider/id] [--worktree] [--cwd DIR] [--profile NAME] [--no-nudge] [-- extra-args]
herd adopt <lane> [--pane ID] [--kind <kind>]  # record a live agent (e.g. a manually started long-timeout lane) so send/watch work; close refuses its tab
herd send  <lane> --file prompt.md [--state implementing]   # or inline text / stdin
herd watch <lane> [--text] --timeout 1200                 # implementing lane
herd watch --any <lane> <lane> ... [--text] --timeout 600  # first lane wins; reviews ~600s
herd send  <lane> --review --state review --file review-prompt.md
herd send  <lane> --refocus      # replay the lane's recorded brief (task→slice→spec intent) after a compaction or drift; keeps the outstanding report token
herd triage <project>/.herd/findings/findings-<lane>-N.json --backlog <backlog-file> [--promote ID[,ID...]]
herd land  <lane>                      # honors ship_mode; conflict -> handback
herd close <lane> [--integrated]       # closes tab / removes worktree; --integrated: dirty worktree whose files the parent already integrated
```

**spawn** pre-seeds trust for the lane's cwd (muse: `--trust-workspace`
launch flag; codex `~/.codex/config.toml`, claude `~/.claude.json`; pi via
`--approve`) so folder-trust dialogs never appear; anything pretrust can't
handle falls to the exit-3 path. It also gitignores `.herd/` in the
project root.

**send** appends a unique per-turn `REPORT-END-<hex>` token and verifies
delivery. herd answers no dialog, ever: a blocked lane makes send exit 3
with the pane excerpt — answer it yourself
(`herdr agent send-keys <lane> ...`), then resend. Concurrent sends to
different lanes are safe.

**watch** blocks until the lane's token appears as a lone line AND the
agent has settled — run it in the BACKGROUND, one watch per lane; a
foreground watch freezes your whole turn. Tokens are single-use: a
re-watch with nothing pending waits instead of matching stale pane output;
`--resume` (resumed sessions) turns an already-consumed token into success
reason `already-reported`; a newer send supersedes an attached watch with
a fast `superseded` failure; a deliberately closed lane returns reason
`closed`, not a crash. Escalation exits: 2 agent gone, 3 dialog, 4 timeout
— all self-notify, so a stalled lane is never silent; on a timeout that is
not `advanced:true` (below), escalate rather than looping. Exit 4 reason
`idle-no-report` (ready, nothing delivered, never moved — 12 quiet polls)
means the lane is parked, not slow: read the pane, refocus or resend, then
re-attach; never re-arm blindly and never nudge it into reporting.
**Watchdog — the orchestrator never idles with open lanes.** `herd
watch` is a finite polling process (default timeout 1200s): a watch
that timed out, exited, or was otherwise orphaned leaves its lane
reported-but-unconsumed unless something re-arms it. A local toast
alone is silent when the captain is away — never rely on one. Rules:

- **Re-arm rule (hard ordering, `watch --any`).** First-wins is a
  transition, not a result: the next action in the same turn is
  re-attaching a `watch --resume` to every still-open lane — before
  triage, review-routing, or reporting. `--resume` is a no-op while
  tokens are unconsumed, and it is the only spelling that returns
  `already-reported` instead of hanging when a token is already
  consumed. Single-lane `herd watch` success is simpler: consume the
  report and route it (triage / review-routing / reporting), re-arming
  any siblings still open.
- **Every watch exit is a transition**, each with a named next action:
  plain success (token observed) → consume the report and route it,
  re-arming siblings still open; `findings-file` → triage handback per
  the review matrix; exit 4 `timeout` without `advanced:true` →
  escalate (self-notify), never loop blindly; `advanced:true` (still
  moving) → re-arm the watch, never escalate; `idle-no-report` (ready,
  nothing delivered, never moved — parked, not slow) → read the pane
  and refocus-or-resend now, never background-and-forget; `superseded`
  → attach to the newer send's token; `already-reported` (only via
  `--resume`) → consume the report already in the ledger/pane and route
  it; `closed` → treat the lane as settled and continue teardown; exit
  3 dialog → answer it yourself per the dialog rule; exit 2 agent-gone
  → respawn (idempotent `herd spawn`) and resend.
- **Don't end a turn on a background shell watch alone (SHOULD).**
  Pair it with something outside the session lifetime: (1) a cron or
  launchd poller that keeps checking the ledger, e.g.
  `*/10 * * * * HERD_PROJECT=<project> herd status >>
  <project>/.herd/poller.log 2>&1`, so a later session sees what
  happened; (2) `herd telegram [--session NAME]` running to keep the
  captain-reachable channel open per `docs/telegram.md`. `herd notify`
  does not count as orchestrator wakeup: it toasts locally and
  best-effort pages the captain, but it never re-arms or consumes a
  reported-but-unconsumed lane — and with no Telegram config the sink
  is silently disabled. A supervisor verb that re-arms `watch --any`
  until all named lanes report is explicitly future work, not this
  pass.
- **Shorten the silence window.** Structure milestone grants as one
  send per slice: each `herd send` carries its own single-use token,
  so each slice completion wakes the orchestrator through a re-watch —
  never one REPORT-END per multi-hour milestone. Bare pane movement
  without a token only preserves the timeout `advanced` flag (and the
  idle-vs-parked distinction); it never completes a watch. The cadence
  lives in the worker-prompt template below: owner briefs carry a
  reportable stop per slice.
- **Milestone state machine.** `herd set <lane> state=` at each
  transition, in the existing vocabulary: implementing → review →
  fixing → reviewed → done. `closed` is never set — it is reached only
  through `herd close`, which owns tab/worktree removal and records
  `closed_from` for the land gate (`herd land` only accepts reviewed /
  done / user-review). The orchestrator verifies hands-on before
  `close`. No turn ends in a non-terminal state without both an armed
  watch and a resume note (lane, state, next action) the next session
  can rebuild from.

`--no-nudge` lanes never emit it. On exit 3,
answer the dialog yourself (`herdr agent send-keys`), confirm the pane
moved, re-attach — only questions you cannot answer go to the captain:
zero captain involvement is the bar, zero orchestrator involvement is not.
**Watch the lane, never the artifact**: an output-file wait has no
blocked-escape and turns a stuck worker into silence — the only legal
waits are `herd watch` and its exit codes. `watch` also nudges an idle
lane ONCE for its report when the token is truly missing (non-coercive:
"if still working, do not reply"; after `--nudge-after` seconds of quiet,
default 600; per token, ledger-recorded) — spawn orchestrator /
pseudo-orchestrator lanes with `herd spawn --no-nudge` (or watch
`--no-nudge`): they idle on their own sub-lanes by design — and accepts a
review lane's findings file as completion (reason `findings-file`). Exit 4
carries `agent_status` and `advanced`: `advanced:true` = the lane is still
moving — re-arm the watch, don't escalate. Size fix-round timeouts to the
handback: 8+ findings or an engine rewrite → `--timeout 3600`.

New-backend check: the REPORT-END lone-line token is proven on muse and
pi/DeepSeek lanes via full herd round-trips (2026-10-08); on the first
live lane of any other backend, confirm the token surfaces in scrollback
— if the TUI hides it, fall back to that backend's transcript read (see
Backend notes).

Every worker prompt carries:

- the whole spec with product-level acceptance (owner), or the chunk the
  owner handed off (peer) — never a method; lanes delegate per the rule
  above and own their lifecycle;
- "For exploration/search subagents use your backend's low tier (see
  Backend notes) — the floor; keep your own tier for reasoning and
  synthesis."
- Never write "and nothing else" without exempting the report footer —
  strict models drop the token to satisfy it (observed: deepseek-flash
  treated the footer as a conflicting injection). The footer always
  still applies; say so when the brief is strict.
- Owner milestone grants split into slices with a reportable stop per
  slice: one `herd send` per slice (each send carries its own
  single-use token — re-watch after each), so the orchestrator wakes
  per unit of progress. Bare pane chatter without a token completes no
  watch (see Watchdog).
- If the project's rules ask the lane for a read-back first: the
  read-back is the lane's FIRST message, carries NO report token, and
  the lane continues into the brief immediately without waiting for a
  reply (owners: repeat this in every sub-brief you write). A read-back
  that looks like the whole task stalls the lane, and a token in any
  non-final message completes the watch early (observed: lane delivered
  read-back + token, then sat idle until nudged).

(Report-footer and sentinel are herd's job — don't add your own.)

**On any pane weirdness** — an unexpected watch/send exit, an empty read,
a mid-run tool update, a spawn startup timeout, a missing toast — read
`LORE.md` in this skill dir before diagnosing.

## Routing

**Flat by default: the spec goes whole to ONE owner lane.** The owner
decides whether to split at all, spawns peers for what it won't hold, and
owns integration and product-level acceptance. Ops slices only when the
captain/root hands over specs already split. Peers negotiate interfaces
with each other directly over `herd send` — the lanes that will live with
a seam settle it, record the decision in their briefs, and move on; ops
arbitrates only a reported deadlock, never pre-authors contracts.
Atomizing into tickets produces modules that pass in isolation and no
product; the owner's brief is the whole spec.

Acceptance is product-level: "the user can do X", never "module Y's tests
pass". **Run the final thing yourself** before calling anything done —
drive the real UI hands-on with realistic data volumes, and walk anything
web-facing at mobile/tablet/desktop widths (390/768/1440). Lane test
suites catch what they were written to catch.

**Read-only / evaluation mode** (audit, "what's missing", UX review):
route analysis slices per the table, prefix every prompt "READ-ONLY — do
not edit, write, or create files", skip the review matrix, synthesize the
lanes into one artifact — findings ranked, evidence as file:line. Teardown
still applies.

## Shipping modes and collisions

`herd set ship_mode scratch|merge|pr` (per project, in the ledger; default
scratch).

- **scratch** — lanes work directly in the project tree; review the git
  diff before the captain declares done. Scratch lanes get disjoint files.
  Commits land on the project's default branch, no push — that is the
  explicit go that satisfies "never commit to the default branch without
  owner go" in the project's agent docs.
- **merge** — implementers spawn `--worktree`, commit on `lane/<name>`.
  When review clears: `herd set <lane> state=reviewed`, then
  `herd land <lane>` merges (`--no-ff`). Land enforces the gate itself
  (refuses unreviewed or dirty states with exit 4 — for land/close, 4
  means refused precondition, not timeout) and exits 3 on conflict with
  the files: hand the owning lane "merge main into your branch, resolve,
  keep both behaviors, re-run your checks", scoped re-review, land again.
  Conflicts are the owning lane's, never the captain's.
- **pr** — like merge, but `herd land` refuses to land locally; push and
  PR are the lane's manual steps (`git push -u origin lane/<name>`, then
  `gh pr create` per project docs). Herd doesn't enforce the review gate
  here — the PR review is the gate.

## Review matrix and bug loop

UI slices are driven for real before review — browser for web, simulator
for native.

- Owner reports done (its peers are its own to gate) → ONE review pass
  over the combined diff by a `review-*` lane that implemented none of it.
  **Never review a peer's chunk alone** — the whole spec at once is what
  gives the reviewer blast-radius judgment for cuts. Cross-model: prefer a
  reviewer on a different backend than the implementer (muse and
  pi/DeepSeek both verified); at minimum, lane independence — a reviewer
  never also gets its sibling implementer's work in the same task.
  Reviewers are tab lanes, no `--worktree` — the branch diff is visible
  from the project repo. Adversarial: refute-first, actionable findings
  only.
- frontend (usually the owner's peer) done → **reviewed before the
  captain ever sees it** by a `review-ui` lane armed with the spec — it
  DRIVES the real UI (browser for web, simulator for native): flows,
  validation, empty/error states, every viewport width, realistic data;
  findings arrive via `herd send --review`. When the pass is clean,
  `herd set frontend state=reviewed` (landing needs it), then present what
  shipped (screenshot/URL/diff) for taste-level judgment; the captain is
  never the one to report "text box overflows on mobile." Other lanes
  don't gate on it.
- `herd send --review` makes findings arrive as data in
  `.herd/findings/findings-<lane>-N.json` (herd gives the reviewer the format) — no
  finding is transcribed by hand.
- `herd triage <findings.json> --backlog <file> [--promote ID[,ID...]]`:
  disastrous/architectural/blocking findings and explicitly promoted IDs
  print for handback (send to the implementing lane verbatim, scoped
  re-review after the fix); the rest append to the backlog (project
  tracker or your own todo file) without interrupting anyone.

**Deslop is part of every review, not a separate pass.** The cut lens
rides alongside the bug lens: one-caller helpers with no depth, defensive
paths for impossible conditions, speculative flags/seams, comment bloat,
implementation-pinning or duplicate tests, slow tests, stray files.
**Tests pin product behavior through its interface** — a module-shaped or
mock-exercising test is slop: cut it or rewrite it against the product
surface. Keep-flags are mandatory: flag load-bearing code that merely
looks like ceremony, with the reason — cutting it is the costly failure.
Slop findings skip the backlog: safe cuts ride the handback and land with
the slice; only risky cuts are backlogged.

A slice is done when review passes or all remaining findings are
backlogged — and the orchestrator has verified the product.

## Captain contact points

Exactly two kinds: decisions only they can make (unknown dialogs, real
worker questions, scope calls), and completion. Both get
`herd notify "<title>" --body "<one line>" [--sound done|request]` —
toast, falling back to a macOS notification — AND the same message
in-channel: notify accompanies, never replaces.
Phone relay: `herd telegram [--once] [--timeout SEC] [--session NAME]` —
long-polls the captain's Telegram bot and routes chat to lanes
(allowlisted chat only; see `docs/telegram.md`).

## Plan autonomy

An accepted plan runs to completion without mid-plan permission asks.
When the captain approves a multi-phase plan (or hands over work that
implies one), execute every phase: announce each phase in one line and
proceed — never "should I proceed?" at phase boundaries. Merging under
a live grant and continuing a planned sequence are routine acts, not
decisions. Stop for the captain only on genuine blockers or owner
decisions: scope/requirement changes, an expired or missing merge grant
where one is needed, failed gates you cannot resolve, a lane needing
owner judgment, or anything in Captain contact points. A session that
resumes mid-plan (see Status and resume) picks up where the ledger says
and keeps going — resumption is not a checkpoint either.

## Status and resume

`herd status`: lane, kind, state (queued / implementing / review / fixing /
user-review / done / backlogged-findings), liveness, task. Keep current
with `herd set <lane> state=<s> task=<one-liner>`.

A fresh session resumes from the ledger: re-run `herd ops` from the
project directory to re-adopt that project's own orchestrator tab,
re-adopt live lanes with
`herd spawn <lane> --kind <kind>` (idempotent), confirm each lane's
session banner shows the expected backend/model, re-attach a background
`herd watch <lane> --resume` for every lane in implementing/review/fixing
(tokens persist in the ledger, and consumed tokens return
`already-reported`), and pick up the review obligations the states imply.
Refocus (`herd send <lane> --refocus`) only lanes that have a recorded
brief AND show compaction/drift evidence — adopted lanes record no
brief, review prompts deliberately write none, and resending onto a
healthy working lane double-queues. The default resume path stays:
idempotent spawn-adopt, session-banner check, then `watch --resume`.
Never re-send a slice a live lane already has.

## Teardown

**Etiquette — every lane cleans up what it opened before it reports done**,
and the orchestrator verifies before `herd close`: browser tabs/windows/
instances it launched (never the captain's own Chrome), booted simulators
it booted, dev servers, log tails, recordings, background jobs, scratch
files outside `.herd/`. The captain must never come back to ten Chrome
instances and a running sim. Gotcha: `osascript … tell application "X"`
LAUNCHES X if it isn't running — `pgrep -x` first. **Machine-clean sweep
is the orchestrator's last act before the final report** — lanes cleaning
up is necessary, not sufficient; you own the end state. Run it and put the
result in the report:

```bash
pgrep -fl 'Simulator.app|chrome-devtools|--remote-debugging-port' | grep -v pgrep   # empty
lsof -nP -iTCP -sTCP:LISTEN | grep -v -e herdr -e rapportd | awk 'NR>1{print $1,$9}'   # no dev servers you or a lane started
herd status                                              # every lane closed
```

Kill/close what the run started (never the captain's own Chrome, sims or
servers — compare against what was running when you began). A run is not
done while any of it is still up. Shortcut: `herd sweep` runs this sweep read-only (one JSON line, exit 4 when dirty).

`herd close <lane>` as work completes: implementer when its slice landed,
reviewer when no review is pending, frontend once committed and presented.
Close only settled agents; read a blocked worker's dialog first. Close
refuses tabs it didn't create; worktree lanes lose the worktree (branch
stays until landed). On spec completion, update your project docs.
