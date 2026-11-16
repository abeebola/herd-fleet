# Native mobile app (future spec, no code)

Goal: a phone app for the captain that does what the SSH-plus-Termius
setup does today, with push instead of polling. This doc records the
target architecture so a later build (or bought tooling) can be judged
against it. Nothing here is implemented.

## Requirements

- See lanes, orchestrator, and ledger state from the phone.
- Read lane tails and send steering text.
- Get woken on decisions/completions (push), like `herd notify` today.
- No self-hosted cloud relay, no App Store account dependency for v1.

## Target architecture

LAN-first, reusing the verbs that already exist:

- A `herd serve` verb binds the project LAN interface with a token
  (generated at first run, shown once, stored beside the ledger — never
  in the repo). Endpoints mirror the CLI 1:1: `GET /status` (ledger +
  liveness), `GET /tail?lane=&lines=`, `POST /send` (lane prompt),
  `POST /notify-test`.
- The app (or a PWA, which needs no store at all) talks to that API over
  the LAN. Same trust model as SSH today: whoever holds the token drives
  the fleet.
- Push is explicitly out of v1: Apple/Google push needs internet-facing
  infrastructure, which contradicts the no-relay constraint. v1 polls on
  a user-chosen interval while open; push waits for a relay decision.

## Phases

1. `herd serve` read-only (`/status`, `/tail`) + token auth.
2. `POST /send` + phone UI for lane list, tail view, compose box.
3. PWA wrapper so there is nothing to install.
4. Revisit: native shells, push via a relay the captain opts into.

## Open questions (for the build spike, not this doc)

- mDNS vs QR-code pairing for discovering the Mac on the LAN.
- Token rotation UX and multi-phone pairing.
- Whether `herd watch` semantics (done-tokens) should stream to the app
  or stay poll-based.
