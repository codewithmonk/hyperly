# Research: Cancellation

Verified on Linux x86_64, Python 3.15.2, release build of the 002 branch (`057d45a`), against raw local sockets. Library behaviour was read from the vendored sources: hyper 1.13.1, hyper-util 0.1.21, reqwest 0.13.5, pyo3-async-runtimes 0.30.0.

## 1. asyncio task cancellation through pyo3-async-runtimes

**How it works** (`generic.rs`): `future_into_py` adds a done callback to the asyncio future. When that future is cancelled, the callback sends on a oneshot channel; the `Cancellable` wrapper around our Rust future completes, and our future is **dropped**. A result that arrives for an already cancelled future is discarded.

**Does dropping it abort the reqwest request?** Observed from the server side:

| Cancelled while | Caller back in | Server saw the connection close |
|---|---|---|
| awaiting headers | 0.1 ms | at once |
| receiving a buffered body | 0.4 ms | 1 ms |
| TLS handshake | at once | client socket gone |
| uploading 32 MiB to a slow reader | 0.3 ms | 2.6 s later, after reading about 2 MB already buffered |
| uploading, server stops reading | 0.5 ms | see section 2 |

**Verdict**: yes for every phase except a stalled upload.

## 2. Finding: an abandoned upload outlives the request

When the server stops reading, hyper's connection task is blocked flushing data it has already taken. Dropping the request future does not wake it into closing.

| Measured (32 MiB upload, server never reads) | |
|---|---|
| client socket, +25 s | still `ESTABLISHED`, body still held in memory |
| client socket, +40 s | closed, body released |
| after discarding the client | no effect on the socket |
| ended by `send_timeout` or `timeout` instead of cancel | same: 3 uploads left 3 sockets open after 10 s |

- **This already happens in 002**, for task cancel, `SendTimeout` and `DeadlineExceeded`. 002's tests only check that the request slot is freed.
- What ends it on Linux is reqwest's default `TCP_USER_TIMEOUT` of 30 s. That socket option does not exist on macOS or Windows; **what happens there is not verified** and may be "as long as the server keeps the connection open".
- reqwest exposes neither the connection task nor the socket, so it cannot be aborted from outside.
- HTTP/2 is not affected the same way: hyper resets the stream (`h2/client.rs`, `send_reset(CANCEL)`). Read in source, not tested.

**Options** (owner's decision):

| Option | Effect | Cost |
|---|---|---|
| A. Accept and document (recommended for 003) | bounded at about 30 s on Linux; measure macOS and Windows in CI | SC-002 and SC-003 need wording for this case |
| B. Shorter TCP user timeout | faster release on Linux only | can kill healthy but slow connections; nothing elsewhere |
| C. Drive hyper directly instead of reqwest, owning each connection task | abort at once, everywhere | rebuilds pooling, TLS and decompression wiring; larger than this feature |

**Decision**: A, accepted by the owner. Spec wording changed (SC-002, SC-003, US6 scenario 4). The CI probe (run 48865515579, ended by task cancel, `send_timeout=0.5` and `timeout=0.5`, 3 runs each) has now measured every platform:

| Platform | Release of a stalled upload's socket |
|---|---|
| Linux (ubuntu-latest) | 30 s in 9 of 9 runs |
| macOS arm64 (macos-latest) | still open after 600 s in 9 of 9 runs |
| macOS Intel (macos-15-intel) | still open after 600 s in 9 of 9 runs |
| Windows (windows-latest) | still open after 600 s in 9 of 9 runs |

So the exception is unbounded on macOS and Windows. The architect review (section 13 and plan.md, Complexity Tracking) re-approved it per platform with an owner waiver, added the early body release (T036) and made the socket fix a follow-up feature (`specs/004-stalled-upload-socket`).

## 3. Interaction with the A-12 send-timeout gap

Same blind spot, seen from the other side. The engine knows only what it has **handed to** hyper, not what is on the wire (002 FR-024).

- Cancel stops the body being pulled at once. No new data is produced.
- Data already in hyper's and the system's buffers (about 2 to 3 MB here) is still delivered before the close.
- A body smaller than that **arrives complete even though the call was cancelled**. This matches FR-006 and the edge case "the server may have acted".
- The server sees the close only after it has consumed the buffered data, so SC-002's "within 1 s" cannot be promised for uploads.

## 4. GIL during synchronous waits

`send_blocking`, `read_all` and `read_chunk` run inside `py.detach`. Another thread ticking every 1 ms got 913, 915 and 941 ticks during 1 s waits for headers, a buffered body and a stream read. **Verified.**

## 5. contextvars across the bridge (A-4)

All developer code (status rule, response handling) runs on the caller's side of the bridge, not inside the Rust future. A `ContextVar` set before the call was visible to the status rule in both clients and unchanged afterwards. **Verified.** The token needs no context handling: it calls no developer code.

## 6. Cancel mid-body and the pool (A-23)

| Stream closed unread, with | Connections used for the next request |
|---|---|
| the rest never sent | 2: dropped |
| a 4 MiB body still arriving | 2: dropped |
| a 100-byte body already fully received | 1: reused |

hyper drains what has already arrived and closes otherwise (`conn.rs`, `poll_drain_or_close_read`). A reused connection therefore had a complete exchange, so FR-007 holds. **US6 scenario 4 says "partly read"; it must mean "partly received".**

## 7. Ctrl-C today

SIGINT 1 s into a blocked `Client.get` with a 4 s deadline: `KeyboardInterrupt` appeared 3 s later, when the call ended. **Confirmed gap** (FR-021).

**Decision**: the blocking wait wakes every 50 ms, takes the interpreter lock and calls `check_signals()`. If a handler raises, the request future is dropped and the exception propagates. Python delivers signals only to the main thread. Not yet verified, on any platform; Windows needs a CI test.

## 8. Both task and token cancelled

`task.cancel()` raises `CancelledError` in the task whether it comes before or after the awaited future has failed (tried both orders). FR-009 therefore needs no code beyond not catching `CancelledError`. **Verified.**

## 9. Name lookup

hyper-util resolves with `getaddrinfo` on a blocking thread. Dropping the request returns at once and frees the slot, but `abort()` cannot stop a lookup already running: its thread continues until the system resolver gives up. **Read in source.**

**Decision**: document it. Test with a Rust unit test using a resolver that never answers (`ClientBuilder::dns_resolver`, test builds only); no public hook (that is A-15).

## 10. The token

**Decision**: `tokio_util::sync::CancellationToken` is the single source of truth for "cancelled". tokio-util 0.7.20 is already in the dependency tree; it becomes a direct dependency.

- The **reason stays on the Python object**. Held in Rust, a reason such as an exception whose traceback refers to the token would form a cycle Python could not collect.
- `cancel()` does `self._reason.setdefault(0, reason)` then cancels the Rust token: first reason wins, no lock, safe in signal handlers and on free-threaded Python.
- Waiting: `cancelled().await`, which unregisters itself when dropped, so a long-lived token does not grow.

**Alternatives**: a Python `threading.Event` as the source of truth (the engine could not wait on it without polling); `asyncio.Event` (tied to one event loop).

## 11. Where cancellation is observed

**Decision**:

- Engine: each wait (slot, send, redirect hops, each body read) is raced against the token, which is checked first.
- Python: one final check after the engine returns and after the status rule. This is the point at which a call "returns" (FR-014).
- An unread stream: a small task per streamed response waits for the token or for the stream to finish, and drops the body on cancel (US6 scenario 3). It ends with the stream, so none accumulate.

**Precision**: send and receive limits are looked at every 50 ms. A cancel in the gap between such a limit passing and being noticed is reported as cancellation.

## 12. Testing

- **Held-open mock server**: extend `tests/support/server.py` with a route that waits on an event the test controls (before headers, mid-body) and records when the client closes; plus a never-reads mode. No sleeps to line things up.
- **Race test**: release the server and cancel from a barrier, thousands of times; each call ends once with an allowed outcome.
- **Leak test**: open file descriptors via `psutil` (`num_fds`, or `num_handles` on Windows), plus sockets, threads, tasks and free slots.
- **HTTP/2** (US6 scenario 5): needs a test server speaking h2 over the existing TLS fixture. Adds `h2` as a development dependency; Linux only, like the other trusted-HTTPS tests.

## 13. Architect review of the open requirement questions (2026-12-12)

An independent principal-architect and network-specialist review decided seven questions; the owner approved applying them all. Applied to spec.md (FR-006, 007, 011, 014, 015a, 017, 018, 021; SC-001 to SC-003, SC-007, SC-008; edge cases; assumptions), data-model.md and tasks.md.

- Name lookup: call and slot return at once; the thread ends by itself and is counted once ended; no Hyperly resolver deadline.
- "Stalled upload" is a defined term; the exception is stated once and referred to by name.
- Data still arriving after cancel: no size promised; only that no more of the request body is read after `cancel()` returns.
- Event loop: 002's gap limit (50 ms, 100 ms macOS Intel) under a burst of 1,000 cancels.
- Ctrl-C: 100 ms on Linux and macOS, 250 ms on Windows until measured; the poll checks signals only on the main thread.
- Memory: Hyperly-owned memory released within 1 s; the stalled-upload body only when its connection closes.
- Mid-redirect cancel: `response` is `None`; intermediate responses and history are not attached (002 does attach history, as status and URLs without headers, on its own redirect errors; 003 deliberately attaches none).

Not verified by the review: the size of the blocking-thread pool bounding stuck lookups, Windows Ctrl-C latency, and the numbers in SC-008 (calibrate on a first run).

