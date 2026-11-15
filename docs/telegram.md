# Telegram bridge (notify sink + 2-way poller)

Phone access to the fleet without self-hosted infrastructure. One BotFather
bot per herdr session; each poller allowlisted to the captain's chat.

## Setup (captain)

1. Message `@BotFather` on Telegram, `/newbot`, take the token.
2. Message the new bot anything (`/start`).
3. `curl https://api.telegram.org/bot<TOKEN>/getUpdates` and copy your
   numeric `chat.id` from the result.
4. Export both (never commit them anywhere):
   `HERD_TELEGRAM_BOT_TOKEN=<token>` and `HERD_TELEGRAM_CHAT_ID=<id>`.
5. Repeat per named session with a second bot; every poller is allowlisted
   to the same chat id.

## Outbound: `herd notify` sink

`cmd_notify` POSTs `sendMessage` (`chat_id` + plain `text`, truncated to
4096 chars, no `parse_mode`) after the local toast path. Config absent means
the sink is silently disabled. Any failure (network, API error) prints a
stderr note and never fails the command. Stdlib `urllib` only.

## Inbound: `herd telegram [--once] [--timeout SEC] [--session NAME]`

Long-polls `getUpdates` (`timeout` 25s, `allowed_updates: ["message"]`,
`limit` 100). `offset` = last seen `update_id` + 1, persisted per bot
(sha1 of the token — the token itself is never written) in gitignored
`.herd/telegram.json`. Missing or corrupt state recovers with a negative
`offset` (fetch from the end, forget the backlog). The peeked newest
update is confirmed without being routed — resend anything sent while
the poller was down. `getUpdates` and
webhooks are mutually exclusive server-side, so this bot never sets one.

Only updates whose `message.chat.id` equals `HERD_TELEGRAM_CHAT_ID` are
processed; everything else is ignored (offset still advances). Commands:

- `/help` (and `/start`) — command list.
- `/status` — captured `herd status` output, truncated to 4000 chars.
- `/send <lane> <text...>` — raw `herdr agent prompt <lane> <text>`.
  Never `deliver()`: the REPORT-END token is for briefs, not chat.
- Bare text — prompts that context's live orchestrator
  (`ops_agent_name()`); if none is live, replies "run `herd ops` first".
- Unknown `/command` — the help text.

Replies go to the allowlisted chat via `sendMessage`. A failed reply is
logged, never fatal, and the offset still advances (no poison loops).
`getUpdates` network errors — including the fresh-start peek — sleep 5s
and retry until the overall budget (default 3600s, 0 = run until
interrupted); only API errors and budget exhaustion abort the poller.
`--once` does a single cycle and exits, which is what the tests use.

Multi-session: the poller inherits its pane's socket like every other verb,
so it sees exactly one session. Run one `herd telegram` per named session
(`--session`/`HERD_SESSION` mirrors `cmd_ops`), each with its own token.
A single bot must never feed two pollers — Telegram serves each update
stream to one `getUpdates` consumer. Session-prefixed routing on one bot
is deferred: it needs cross-session send/status plumbing per command.

## Non-goals

- No webhook mode, no inbound ports, no new dependencies.
- No secrets in repo, ledger, or offset file (token hash only).
- The poller never kills, closes, or merges anything.
