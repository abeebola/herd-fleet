# Releases and rollback

Tags are the releases. Install pins to a tag (or stays on `main`);
rollback is one `bootstrap.sh` command. No changelog machinery beyond
the tag message.

## Cutting a release

From a clean checkout of `main`:

1. Suite green: `/opt/anaconda3/bin/pytest tests/ -q` from the repo root
   (never bare `pytest`).
2. Self-review the diff since the last tag (`git log <last-tag>..main`,
   plus the diff itself); fix or backlog anything blocking.
3. Tag `main`: `git tag -a vX.Y.Z -m "vX.Y.Z"`.
4. Push the tag: `git push origin vX.Y.Z`.

## Installing a pinned version

Fresh machine:

```sh
git clone --branch vX.Y.Z https://github.com/abeebola/herd-fleet.git && cd herd-fleet && ./bootstrap.sh
```

Existing checkout (stays where it is, checks out the tag instead of
`main`):

```sh
./bootstrap.sh --version vX.Y.Z
```

Default stays `main` (no flag, no pinning). An unknown version is
refused with the available list:

```sh
./bootstrap.sh --version v9.9.9
# bootstrap: unknown version 'v9.9.9'; available versions: ...
```

Pass `--version main` to return a pinned checkout to the `main` branch.

`bootstrap.sh --version` fetches tags first, checks the tag out, then
re-runs the pinned tree's own `bootstrap.sh` — so the reinstall (skill
for `muse`, re-link for `pi`) always runs the pinned code. The running
version is visible via `herd version` (release tag, or commit sha on
untagged `main`); the skill preflight prints it, so paste it into any
bug report. Single source: `bootstrap.sh` derives it from git at
install time into `skills/herdr-fleet/VERSION` — never hand-edit that
file per release.

## Rollback: one command

From the machine whose install is broken (needs only `git` + network):

```sh
./bootstrap.sh --version <previous tag>
```

then confirm:

```sh
herd doctor
/opt/anaconda3/bin/pytest tests/ -q
```

## Lane-safety note

A checkout or rollback only affects the harness install: this repo,
the installed doctrine (the `muse` skill copy, or the `pi` symlink),
and `~/.local/bin/herd`. It never touches live lanes or ledgers —
those live in other project checkouts (`<project>/.herd/ledger.json`)
and keep running against the backend CLIs, not this repo.

If a harness upgrade lands mid-milestone: finish the milestone first,
then upgrade. If you cannot wait, re-run `bootstrap.sh` (pinned or
not) and resume with `herd ops` — lane tokens persist in the ledger,
and idempotent `herd spawn <lane> --kind ...` re-adopts live lanes.
