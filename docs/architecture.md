# Architecture: how the harness fits together

How `bin/herd` tracks work, ships it, waits for it, and where herdr
takes over. For the operator loop, see [quickstart](quickstart.md).
For failure paths, see [troubleshooting](troubleshooting.md).

## Ledger: `.herd/ledger.json`

The ledger is the per-project record of lanes. Project means the
current directory, or `HERD_PROJECT` (`bin/herd:84`). The ledger lives
at `<project>/.herd/ledger.json` (`bin/herd:86`).

Shape: a top-level object with `ship_mode` (default `scratch`) and
`lanes` (`bin/herd:290`). Each lane records its `kind`, `pane`,
`tab`, `cwd`, `base`, `branch`, `workspace`, `git_worktree`, `state`,
`ours`, `model`, `extra`, `token`, `brief`, and findings pointers.

All writes go through a locked read-modify-write (`bin/herd:310`).
The lock file is `.herd/lock` (`bin/herd:315`). Files are owner-only
mode `0600` because prompts and routes transit them (`bin/herd:306`).
A corrupt ledger is moved aside to `ledger.json.corrupt`, never silently
rebuilt (`bin/herd:292`). Herd refuses to create a ledger in the home
directory (`bin/herd:265`).

Siblings: `.herd/briefs/brief-<lane>.md` holds the last non-review prompt
(`bin/herd:1889`). `.herd/findings/findings-<lane>-N.json` holds review output
(`bin/herd:1901`). `.herd/ops.json` remembers the last effective ops
launch per ops name, never the ledger (`bin/herd:334`). First spawn in a
git project appends `.herd/` to `.gitignore` (`bin/herd:835`).

`herd status` joins the ledger against live agents (`bin/herd:1946`).

## Ship modes

One mode per project, stored as `ship_mode` (`bin/herd:1997`).
`herd land` behaves per mode (`bin/herd:2082`).

- `scratch` (default): lanes edit the project tree directly. `land`
  prints a no-op note (`bin/herd:2084`).
- `merge`: lanes work on `lane/<name>` branches in managed worktrees.
  `land` merges with `git merge --no-ff --no-edit` after the review
  gate passes (`bin/herd:2129`). Only states `reviewed`, `done`, and
  `user-review` may land (`bin/herd:117`). A missing branch record is a
  hard error, never a silent skip (`bin/herd:2099`).
- `pr`: like merge, but `land` only reminds. The lane pushes and opens
  the pull request itself (`bin/herd:2101`).

Spawn with `--worktree` creates the branch and worktree
(`bin/herd:861`). `close` on a worktree lane removes the worktree entry
after the tab closes (`bin/herd:2230`).

## Watch and the report-token protocol

Each `send` mints a fresh token of the form `REPORT-END-<hex>`
(`bin/herd:1668`). The token is appended as a footer demanding a final
message ending in that lone line (`bin/herd:184`). The lane record
stores it as `token` (`bin/herd:1702`).

`watch` polls the pane for that lone line (`bin/herd:1849`). Defaults:
1200s timeout, nudge after 600s of quiet (`bin/herd:1729`). Idle means
12 quiet polls with no token and no movement. A lane that worked gets
one nudge message asking for the report (`bin/herd:1834`). A lane that
never moved exits fast as `idle-no-report` instead (`bin/herd:1913`).

Consumption is exactly-once per token. The first watch to observe the
token stamps `watched_token` under the ledger lock; a concurrent watch
sees the stamp and stands down (`bin/herd:1799`). A newer `send`
supersedes an in-flight watch (`bin/herd:1874`). Review sends also set
`findings_token`; when the findings JSON file parses as a list, watch
can complete on the file instead of the pane token (`bin/herd:1899`).

Two fallbacks cover pane redraws. The pane revision decides advancement;
tail equality is only the fallback (`bin/herd:1792`). For `pi` lanes,
compaction can redraw over the token, so watch also scans the newest
session jsonl for a trailing assistant message ending in the token
(`bin/herd:593`).

`watch` never answers dialogs (`bin/herd:1922`). Persistent `blocked`
state is escalated to the captain after 3 polls (`bin/herd:1925`).

## Notify

`notify(title, body, sound)` calls `herdr notification show` and falls
back to `osascript` when herdr reports nothing shown (`bin/herd:821`).
Watch uses it for agent-gone, idle, dialog, and timeout events
(`bin/herd:1869`). `herd notify` exposes the same path by hand
(`bin/herd:2872`).

## The herdr boundary

Herd owns intent: ledger, prompts, tokens, review gates, and teardown
policy. Herdr owns mechanics: tabs, panes, agents, workspaces,
worktrees, the server, and the TUI.

Herd shells out to herdr for: `agent list/get/read/prompt/start`,
`tab create/focus/close/list`, `pane list`, `worktree create/remove`,
`workspace create`, `server`, `notification show`, and session attach
(`bin/herd:230`). Herd never reimplements those. Server-needing verbs
boot a headless server when none answers (`bin/herd:397`). Pure-local
verbs (`set`, `triage`, `land`) and the notify fallback never boot one
(`bin/herd:399`).

Only `herd ops` carries an explicit session flag into herdr
(`bin/herd:214`). Every other verb rides its own pane's session
untouched, so an exported `HERD_SESSION` never reroutes lane commands.
