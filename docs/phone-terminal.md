# Phone as a second terminal

Your phone can be a second shell on the same daemon: an SSH client
(Termius or Blink) logs into the Mac as another shell driving the same
herdr server — not a mirror of the desktop window, a second keyboard on
the same tabs. Setup is one-time; the daily flow is two commands.

## One-time setup

1. On the Mac, turn on Remote Login: System Settings → General →
   Sharing → Remote Login. Note the Mac's hostname (or LAN IP) and your
   macOS username. SSH is reachable on the local network only (no port forwarding).
2. Keep the Mac awake while you work from the phone (a sleeping Mac
   drops the SSH connection; the daemon and its tabs keep running and
   you reattach after).
3. Install Termius or Blink from the App Store and add a host: the
   Mac's hostname/IP, your macOS user, key auth preferred. SSH port 22
   unless you changed `sshd_config`.
4. Away from home this only works over a VPN back to your LAN
   (Tailscale or equivalent) — plain SSH over the internet to your Mac
   is out of scope for this doc.

## Shell env on the phone

Every SSH shell needs the same two binaries the desktop uses:

```sh
command -v herd herdr   # expect ~/.local/bin/herd and your herdr binary
```

`bootstrap.sh` links `bin/herd` to `~/.local/bin/herd` and tells you to
put `~/.local/bin` on `PATH` when it is missing — if the phone shell
cannot find `herd`, add that directory to `PATH` in the shell profile.
`herdr` must be on `PATH` too (`herd doctor` fails its `herdr_binary`
check otherwise).

Then point `herd` at the project. `bin/herd` uses the current directory,
or `HERD_PROJECT`:

```sh
cd ~/path/to/project          # same checkout the desktop uses, OR
export HERD_PROJECT=/abs/path/to/project
```

`herd` refuses to create a ledger in your home directory, so always `cd`
or export first. Confirm with:

```sh
herd doctor   # gate on the `ready` field
herd status   # lanes with live/DEAD liveness (stray rows carry pane ids)
```

## Finding and attaching the right tab

- Default session: attach a second viewer with plain `herdr`. You see
  the same tabs as the desktop; `prefix+n` / `prefix+p` move between
  them, `prefix+q` detaches (everything keeps running after you detach).
- Named session: when the desktop runs `herd ops --session NAME` (or
  exports `HERD_SESSION=NAME`), attach from the phone with
  `herdr --session NAME` — or `herd ops --session NAME`, which adopts
  the ops tab and attaches that session's viewer. `HERD_SESSION` scopes
  `ops` only; every other `herd` verb rides the pane socket untouched,
  so never export it for lane commands.
- Peek without attaching: `herdr agent read <lane> --source
  recent-unwrapped --lines 100` prints a lane's recent scrollback.
- `herd ops` from the phone adopts the same per-project ops tab the
  desktop uses (`ops-<directory>-<hash>`). If the desktop TUI is already
  attached, `herd ops` says so and does not open a second viewer —
  attach one explicitly with plain `herdr` instead.

## Limits

- **LAN-only.** Remote Login is reachable on your local network (or VPN
  back to it). No port-forwarding guidance here.
- **No push notifications.** `herd notify` shows on the Mac only; the
  phone gets nothing on completion. Poll instead: keep the viewer open,
  or run `herd watch <lane>` / `herd status` from the phone shell.
- **One operator at a time.** Two keyboards in one tab interleave —
  coordinate with whoever sits at the desktop, and detach (`prefix+q`)
  when you step away.
- **Disconnects are cheap.** Dropping SSH never touches the daemon:
  tabs keep running, so just SSH back in and reattach. `herd status`
  shows what finished while you were gone.
