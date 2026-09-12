# Follow-up: bound the socket release of a stalled upload

Status: stub, not specified. Raised by the 003 architect review (2026-12-12).

## Problem

When a request is cancelled, times out on `SendTimeout` or `DeadlineExceeded` while a server has stopped reading a large upload, the call, slot and request body are released at once (003), but the connection stays open until the operating system gives up.

| Platform | Measured release (probe `scripts/probe_stalled_upload.py`, 9 runs each) |
|---|---|
| Linux | about 30 s (reqwest's default `TCP_USER_TIMEOUT`) |
| macOS arm64 | not released within 600 s |
| Windows | not released within 600 s |
| macOS Intel | pending |

## Why it is not in 003

reqwest's connector layer cannot reach the socket (its connection types are private), and socket options do not bound a zero-window persist stall on macOS or Windows (stated from memory, to be verified).

## Options to evaluate

- Drive hyper directly, owning the connection task, so a cancel can drop the socket.
- A custom connector that returns sockets Hyperly can shut down on cancel.

Success: the socket is closed within a documented bound on every platform after a cancel, `SendTimeout` or `DeadlineExceeded`; the 003 limit (spec "Stalled upload") is removed.
