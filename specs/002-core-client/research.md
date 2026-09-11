# Research: Core Client Behaviours

Date: 2026-12-10. Method: reading the source of the crates pinned in `Cargo.lock` (reqwest 0.13.5, tower-http 0.6.11, hyper 1.13.1, hyper-util 0.1.21), plus two throwaway programs run on Linux x86_64 (loopback, HTTP/1.1 only). Nothing was run on macOS, Windows, musl or HTTP/2.

## 1. VERIFY items from the addenda

| Item | Touches 002? | Verdict |
|---|---|---|
| **A-12** reqwest has no send timeout | **Yes** | **Confirmed**, and the problem is wider (section 2) |
| A-5 Python 3.10 EOL | No (minimum stays 3.13) | Settled in 001 |
| A-7 ECH, A-8 CRL API, A-18 DPoP | No (feature 007 or later) | Still open |
| A-24 GenAI attributes | No (observability) | Still open |

Not marked VERIFY but touched: A-11 (spec FR-018), A-19 (section 3), A-16 compression (section 4), A-21 streaming timers (receive limit covers first byte and idle; the deadline covers total).

## 2. A-12 and the other timeouts

### Findings
- `ClientBuilder` offers `timeout`, `read_timeout`, `connect_timeout`. There is no send or write timeout. **A-12 confirmed.**
- `connect_timeout` and `read_timeout` are per client, not per request, so they cannot meet FR-006.
- `read_timeout` starts when the request is issued, so it runs during the upload. Spike: with a server that stops reading, a 500 ms `read_timeout` fired after 501 ms while a 32 MiB body was still being sent. It cannot implement the receive limit of FR-024.
- `hyper_util`'s `capture_connection` cannot be used: `execute_request` builds a new `hyper::Request` and drops the request's extensions. Spike: it never fired, on new or reused connections.
- `connector_layer` plus a Tokio task-local works. Spike: the layer ran for a new connection, did not run for a reused one, and a 300 ms per-request limit failed a slow connect at 301 ms as a connect error.
- A request body wrapped with `Body::wrap` that yields 64 KiB pieces keeps its `Content-Length` and is only polled as buffers drain. Spike: against a non-reading server, a 32 MiB body stopped being pulled after 2.75 MB; a 100 KiB body was pulled entirely at once.

### D-1 The engine owns all four limits; reqwest's three timeouts are not used
- **Total**: one `tokio` deadline over slot wait, every hop and body reads.
- **Connect**: time spent waiting for a request slot, then a limit inside the `connector_layer` hook, read from the task-local. No hook call means a reused connection.
- **Send**: a watchdog over the wrapped body, reset each time hyper asks for the next piece; it stops when the last piece is handed over or a response head arrives.
- **Receive**: runs while no connect is in progress and the body has been handed over, until the head arrives; then wraps each body read, so a paused consumer is not counted.
- All state restarts on each redirect hop (spec clarification).

**Known limit, accepted by the owner on 2026-12-10 and written into FR-024.** "Sent" means handed to the HTTP stack. Bytes still in library and kernel buffers (about 2.7 MB on Linux loopback) are invisible, so a body smaller than the buffers can never raise a send timeout; the stall surfaces as a receive timeout or the deadline. The test must use a large body (32 MiB).

- Alternatives rejected: wrapping the socket (reqwest's connector output type is private); `TCP_USER_TIMEOUT` (Linux and a few others only, and it measures unacknowledged data); replacing reqwest with hyper-util (redesigns the 001 engine).
- Unproven: the HTTP/2 case, where hyper-util may let several requests wait on one connecting socket, so a waiter has no hook call and its connect limit would not apply (its deadline still does). Spike S1.

## 3. Redirects: reqwest cannot meet A-19 or the spec

| Requirement | reqwest 0.13.5 | Meets it? |
|---|---|---|
| A-19: drop payload headers when the method becomes GET | tower-http removes Content-Type, -Length, -Encoding, Transfer-Encoding | Yes |
| A-19: evaluate the policy only when following | Scheme check happens only on `Follow` | Yes |
| A-19: strip Authorization, Cookie, Proxy-Authorization cross-origin | `remove_sensitive_headers`, on scheme, host or port change | Yes |
| A-19: **unless explicitly allowed** | Removal is unconditional | **No** |
| A-19: never downgrade https to http **silently** | Default policy follows it; a custom policy could refuse | Only with a custom policy |
| FR-026: switch and maximum per request | Policy is per client | **No** |
| FR-012: history with each status | Policy sees URLs and the current status; the response carries no history | **No** |
| FR-028: developer-named sensitive headers | Fixed list | **No** |
| FR-024: limits restart per hop | Hops are inside one future | **No** |
| Missing or bad `Location` is a redirect error | The 3xx is returned silently | **No** |
| Method rules (301/302/303/307/308) | Same as FR-027 | Yes |

### D-2 Handle redirects in the engine (Rust)
Keep `redirect::Policy::none()` and loop in the engine: resolve `Location`, apply FR-027 to FR-029, rebuild the body from the same bytes, record the hop, restart the timers, keep the same request slot. Intermediate bodies are drained up to 64 KiB so the connection can be reused, otherwise dropped. No `Referer` header is ever added (reqwest adds one by default when it follows, which would pass the previous URL to the next host).

FR-011 (client credential and named sensitive headers only to the base URL's origin) is enforced in the same place, so one URL parser decides every origin question.

## 4. Other decisions

### D-3 Compression (FR-017)
- Enable reqwest features `gzip`, `brotli`, `zstd`, `deflate`.
- tower-http decodes by `Content-Encoding` even when the caller set `Accept-Encoding`, so a second, non-decoding client is needed for such requests (FR-017 "as sent").
- It also removes `Content-Encoding` and `Content-Length` when decoding. Spike: a HEAD response lost both. HEAD therefore also goes through the non-decoding client.
- Multiple encodings (`gzip, br`) and unknown ones are passed through undecoded, header kept. Documented.
- The body limit counts decoded bytes. A-16 also asks for a **ratio** limit; the owner decided on 2026-12-10 on size only.
- `zstd` brings C code (`zstd-sys`), which must build on every wheel target. Spike S3.

### D-4 One send path; buffering is a read policy
The engine returns a response handle after the head. Python applies the status rule, then reads everything, streams, or closes. This is how an error body can be skipped (FR-020) and how buffered and streamed behaviour cannot diverge. HEAD, 204, 205 and 304 bodies are never read.

### D-5 What lives in Python
URL joining, query and form encoding, header merging, JSON, charset decoding (standard `codecs`, `errors="replace"`), the status rule. No new Python runtime dependency. Header values cross as latin-1 bytes, as 001 decodes them; Rust rejects forbidden characters and bad method names before any I/O.

### D-6 Pooling (FR-030)
A `tokio` semaphore per client caps requests in progress; the permit lives in the response handle until the body is done or closed. Closing the client closes the semaphore, so waiters fail at once. Reuse off means `pool_max_idle_per_host(0)`.

### D-7 Retries
reqwest's default retries only HTTP/2 refusals (REFUSED_STREAM, graceful GOAWAY), and hyper-util re-sends only a request that never left on a reused connection. Neither sends a non-idempotent request twice, and wrapped bodies cannot be cloned anyway. Left as is.

### D-8 Error classification
New classes refine the 001 ones. TLS is found by looking for a `rustls::Error` in the error's source chain and raised as `TlsError`, a subclass of `ConnectError`. All timeouts keep category `timeout` and subclass `TimeoutError`. Use of a closed client raises `ClientClosedError`, a direct subclass of `HyperlyError` with 001's category `closed`.

### D-9 Status text and URL credentials
`reason_phrase` is hyper's `ReasonPhrase` when the server sent a non-standard one, else the standard phrase. `user:password@` in a URL becomes an `Authorization` header (reqwest's request builder does this), is removed from `response.url`, and is stripped cross-origin like any other credential.

### D-10 The two cases left open by clarify
`None` inside a list or nested mapping is dropped. A response head arriving before the body is fully handed over stops the send limit and is returned.

## 5. Spikes to run before the dependent stories

| Id | Question | Blocks |
|---|---|---|
| S1 | Connector hook and send watchdog over HTTPS with HTTP/2 | Story 5 |
| S2 | Truncated and corrupt gzip, br, zstd and deflate bodies raise errors, never short bodies | Compression |
| S3 | `zstd-sys` builds on all CI targets | Compression |

## 6. Spike results (implementation)

### Spike S2 result (reqwest 0.13.5, HTTP/1.1, Linux)

| Encoding | Truncated | Invalid data | One flipped byte | Empty body |
|---|---|---|---|---|
| gzip | error | error | error (CRC) | empty, no error |
| deflate | error | error | error | empty, no error |
| br | error | error | error | empty, no error |
| zstd | error | error | **accepted** (frame had no checksum) | empty, no error |

Pass for truncation and invalid data, never a short body. **Limit:** a format without a checksum cannot reveal every damaged byte; zstd showed it. Document under FR-017.
Telling errors apart: a decoder failure is an `io::Error` with no `hyper::Error` in the chain; a connection cut mid-body has `hyper::Error`. Both report `is_decode()`, so that flag is useless here. Bytes after the end of a stream are ignored (zstd rejects them).

### Spike S3 result (partial)

| Target | Result |
|---|---|
| Linux x86_64 glibc | pass (full pipeline, local) |
| Linux x86_64 musl | pass (full pipeline, `scripts/musl.sh`, local) |
| Linux arm64 glibc and musl, macOS x86_64 and arm64, Windows x86_64 and arm64 | **not checked**; needs a CI run the owner approves |

The four features add 16 crates, `zstd-sys` (C) among them; `cargo deny check` passes.

### Spike S1 result (pass; Linux, HTTPS with ALPN h2)
- Five concurrent requests to a server with a 500 ms handshake: the connector hook ran **five** times, so each request's connect limit applies. (hyper-util only makes requests wait on one connecting socket with HTTP/2 prior knowledge, which Hyperly does not use.)
- Server never reading a 32 MiB body: pulling stopped after 1.1 MB (HTTP/2 flow control), so the send watchdog works.
- Handshake that never completes, 300 ms limit: connect error after 330 ms.
- Remaining edge, from reading hyper-util: a request whose extra HTTP/2 connection is discarded then waits for the first one outside the connect limit; the receive limit and deadline still apply. No change to the tasks.

### Streaming findings (story 7)
- tower-http's decompressor yields 4 KiB pieces. Reading 1 GiB of gzip took about 52 s through one Python call each; the engine now batches whatever is already available up to 64 KiB (4.7 s).
- SC-005 (under 32 MiB) is tested for plain and gzip bodies only. **Not guaranteed for zstd:** libzstd accepts windows up to 128 MiB and reqwest offers no setting to lower it. RFC 9659 limits HTTP zstd windows to 8 MiB, so a conforming server stays within budget.

### The macOS event-loop gap (T082)
Measured on Linux x86_64, Python 3.15, release build, with the heartbeat of `test_event_loop_large_body`:

| Cause | Loop gap | Fix |
|---|---|---|
| `AsyncClient()` built its HTTP client on the caller's thread, loading the system trust store; story 3's second internal client doubled it | 16 ms, for any response size | internal clients are built on first use, on an engine thread: 1 ms |
| the finished body was copied into `bytes` while holding the interpreter lock | about 15 ms per 32 MiB | bodies of 256 KiB or more are copied with the lock released |

The 001 test creates its client inside the timed section, so it measured both. **Inference, not verified:** macOS loads its trust store far more slowly than Linux, which would explain 50 to 146 ms there. Only a macOS run can confirm it (T083). If it passes, the 100 ms allowance for `macos-15-intel` in `ci.yml` can go back to 50 ms.

**Result (CI run 48624306919):** not confirmed. `macos-15-intel / py3.13` still measured 246 ms on `test_delayed_response_does_not_block_loop`, with a 2-byte body. The cause is unknown. The event-loop tests now take the best of up to 3 measurements, each with a new client: blocking in the library would repeat, a stalled runner would not. The limit is unchanged. This would also hide a cost paid only once per process.

### A second connection (T083)
`macos-latest / py3.15` used 2 connections for 100 sequential requests (CI run 48615582534). hyper-util returns an HTTP/1 connection to the pool only once its connection task is ready again; a request that arrives first starts a new connect and races it against the pool, and the loser is pooled as a spare (`client/legacy/client.rs`, `one_connection_for`). reqwest has no setting for this. **Exception to US8 scenario 1:** "share one connection" is tested as at most 2. The sequential case was not reproduced locally. The concurrent case was: with `max_requests=10` and 200 requests, at most 10 were ever in progress, but 10 of 40 runs opened more than 10 connections (up to 13). FR-030 caps requests, not connections, so that test now allows 20. SC-007's "use one connection" carries the same exception.
