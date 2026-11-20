# Managed headed browsers (`herd browser`)

Any lane can drive a real Chrome over CDP. Ops (or the lane itself)
starts it with `herd browser`; the lane only ever receives a URL.

## Starting

```sh
herd browser start --lane <lane>        # headed (default), free CDP port
herd browser start --lane <lane> --headless   # background runs
herd browser start --port 9333 --lane <lane>  # pinned port (fails if taken)
herd browser list                       # JSON: id, port, pid, cdp, lane, live
herd browser stop --lane <lane>         # or: stop <id|port|all>
```

Each instance gets its own scratch profile under
`<project>/.herd/browsers/profiles/<id>/` — never the captain's profile —
and a ledger record `{port, pid, profile, lane}`. The port is probed free
and reserved under the ledger lock, so two concurrent `browser start`
calls never collide; each picks the next free port from 9222 up.

## What the lane receives

Exactly one thing: the CDP URL, e.g. `http://127.0.0.1:9222`. Hand it to
the lane in its brief (`herd send`), and the lane connects with
Playwright's `connectOverCDP` — no browser launch in-lane (sandboxed
lanes cannot launch one anyway; see below).

Node (needs the `playwright` or `playwright-core` package):

```js
const { chromium } = require('playwright-core');
const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
const context = browser.contexts()[0];           // harness Chrome's context
const page = context.pages()[0] || await context.newPage();
await page.goto('https://example.com');
await page.screenshot({ path: 'shot.png' });
await browser.close(); // disconnects only — the instance keeps running
```

Python (needs the `playwright` package):

```python
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    context = browser.contexts[0]
    pages = context.pages
    page = pages[0] if pages else context.new_page()
    page.goto("https://example.com")
    page.screenshot(path="shot.png")
    browser.close()  # disconnects only — the instance keeps running
```

`browser.close()` only drops the CDP session; the instance stays up until
`herd browser stop` kills it. Teardown is the starter's job: stop what you
started (by `--lane`), and `herd sweep` verifies — its `harness-browsers`
check fails while any recorded instance is live.

## Sandboxed lanes (codex seatbelt)

The seatbelt blocks in-lane browsers AND loopback TCP by default. Spawn
the lane with network access and drive the ops-started instance remotely:

```sh
herd spawn <lane> --kind codex -- -c sandbox_workspace_write.network_access=true
```

then the same `connectOverCDP` snippet. (Measured live: without the flag,
DNS/TCP fail inside the sandbox; with it, CDP over 127.0.0.1 works while
filesystem writes stay sandboxed.) Unsandboxed lanes (muse/pi default)
need no flag.

## Focus etiquette (recorded choice)

Headed is the default because the captain wants to watch the browser
work. On macOS, headed starts go through `open -g`: the window opens in
the background without stealing focus — click the Chrome icon in the Dock
to watch. (Verified live: `open -g -n -a "Google Chrome" --args …` serves
CDP normally, and PID discovery via the scratch profile still matches the
main browser process exactly.)

- Linux has no `open -g` equivalent, so a headed start there takes focus;
  background runs should pass `--headless`.
- Two concurrent headed instances are two Chrome windows (separate
  profiles); the captain watches either from the Dock/taskbar.
- Headless instances never open a window at all.

## Safety

`browser stop` kills ONLY recorded harness PIDs: it re-reads the live
command line and requires it to still carry the recorded scratch profile
before signaling. A recorded PID that now runs anything else (PID reuse,
the captain's own Chrome) is refused — exit 4, nothing killed. Scratch
cleanup (`profiles/<id>/`) stays inside `<project>/.herd/browsers/`, so
stop can never delete the captain's profile. `herd sweep` reports live
harness browsers as `browser <id> port=… lane=…` strays; foreign
`--remote-debugging-port` processes keep their existing stray flagging.
