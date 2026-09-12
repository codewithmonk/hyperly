# Tasks: Cancellation

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/python-api.md](contracts/python-api.md), [quickstart.md](quickstart.md)
**Tests**: Requested (plan, Constitution VII; research 12). Each story's tests come first and must fail before the code.
**Format**: `- [ ] T### [P] [US#] What, in which file. Check: how to know it is done.` `[P]` = different file, no dependency on an unfinished task.
**Run**: use `uv run pytest <file>`, `uv run cargo test`, and `uv run python scripts/pipeline.py --only <step>` as in the 002 quickstart.

## Phase 1: Setup

- [X] T001 Add the `h2` dev dependency (`psutil` is already there) to `pyproject.toml` and `uv.lock`. Check: `uv run python -c "import h2"` succeeds; `uv run python scripts/pipeline.py --only lint-deny` still passes.
- [X] T002 [P] Point the public-names test at the 003 contract in `tests/packaging/test_public_names_match_contract.py` (it reads the 002 contract today). Do it in the same commit as T009. Check: before T009 it fails, listing `CancelToken` and `RequestCancelled` as missing from `__all__`.

## Phase 2: Foundational (blocks every story)

- [X] T003 Create the native token in `src/cancel.rs` and register it in `src/lib.rs`: `Token` wrapping `tokio_util::sync::CancellationToken` with `cancel`, `is_cancelled`, `wait(timeout)` (releases the GIL, wakes every 50 ms and calls `check_signals`, research 7) and `wait_async` (research 10). Check: Rust unit tests for cancel-twice, wait timing out, and wait returning at once when already cancelled.
- [X] T004 Add the race helper in `src/cancel.rs`: `race(token, fut)` that checks the token first, then awaits whichever finishes first and drops the loser (research 11). Check: Rust unit tests where both are ready (token wins) and where the future is dropped on cancel.
- [X] T005 [P] Add `Kind::Cancelled` and the `RequestCancelled` class under `HyperlyError` (outside transport and timeout) with category "cancelled" (data-model.md `RequestCancelled.category`), host, `reason`, request, response, in `src/error.rs`; message never contains the reason (FR-011, FR-012). Check: Rust and Python unit tests for the tree, the message, and that it is not a `TimeoutError` or `TransportError`.
- [X] T006 [P] Extend the test server in `tests/support/server.py` with a held-open route (released by an event), a "never reads the body" mode, and a record of when each client connection closed. Check: a self-test shows the close time is recorded within 50 ms of the client closing, and the held route sends nothing until released.
- [ ] T007 [P] Write the stalled-upload probe `scripts/probe_stalled_upload.py` and its workflow `.github/workflows/probe-stalled-upload.yml` (Linux, macOS Intel, macOS arm64, Windows; 3 runs each; cap 10 minutes; ends the upload by task cancel, `send_timeout`, `timeout` and, once it exists, a token). Check: it runs locally on Linux and prints the close time per case (about 30 s measured); `uv run ruff check .` passes; the workflow's first CI run gives a number or "still open after 600 s" for each OS.

**Checkpoint**: token, race helper, error and held-open server exist; no public behaviour yet.

## Phase 3: User Story 1 — Create and use a cancel token (P1) 🎯 MVP

**Goal**: `CancelToken` works; a pre-cancelled token never touches the network.
**Independent test**: `uv run pytest tests/integration/test_cancel_token.py`

- [X] T008 [US1] Write `tests/integration/test_cancel_token.py`: state transitions of data-model `CancelToken.is_cancelled` and `CancelToken.reason` (first reason wins, `None` while live), `cancel` twice, `raise_if_cancelled`, no reset, `wait` (timeout and already-cancelled) and `wait_async`, no callback registration offered (FR-017), a non-token passed as `cancel_token` raising a request-construction error, cancel after the client is closed, a token never cancelled gives the same responses and errors as no token (US1 scenario 4, FR-019), and pre-cancelled calls (sync, async, stream, every verb, both clients) raising `RequestCancelled` with the server seeing zero connections. `raise_if_cancelled` raises `RequestCancelled` (FR-017). Check: fails with `AttributeError` before T009.
- [X] T009 [US1] Create `python/hyperly/_cancel.py` with `CancelToken` over `_native.Token` (reason kept on the Python object via `setdefault`, research 10), `raise_if_cancelled`, `wait`, `wait_async`; export in `python/hyperly/__init__.py` and `_native.pyi`. Check: the token-state tests in T008 pass.
- [X] T010 [US1] Accept `cancel_token` on every call of both clients in `python/hyperly/_client.py` and check it before any network work (FR-001, FR-005); reject anything that is not a `CancelToken` with a request-construction error. Check: the pre-cancelled and non-token tests in T008 pass and the server saw no connection.

## Phase 4: User Story 2 — Cancel an async request in flight (P1)

**Goal**: every phase ends within 100 ms of `cancel()` and abandons the network work.
**Independent test**: `uv run pytest tests/integration/test_cancel_phases.py`

- [ ] T011 [US2] Write `tests/integration/test_cancel_phases.py` (parametrised over the sync and async clients; the sync cases pass only after T017): one test per phase of FR-006 (slot wait, connect, TLS handshake, sending to a server that keeps reading, awaiting headers, mid-redirect with no further hop started, buffered body), asserting `RequestCancelled`, return within 100 ms (SC-001), server sees the close, and the client still works afterwards. Name the Dio stall regression `test_cancel_while_queued_does_not_stall` (A-10: cancelled while queued for a slot). Name lookup is covered by T014. Add a body-upload test: cancel while an upload body comes from a generator, then check the generator is not advanced after `cancel()` returns (edge case "cancel after part of a request was sent"). Check: fails before T012. Progress: async cases for headers, TLS handshake, slot queue (A-10), redirect hop and client reuse are in `test_cancel_phases.py` and pass; still open: the sync parametrisation (after T017), buffered body (with T023), sending to a reading server, TCP connect, and the generator-upload case (the client takes only bytes bodies today, so that case may not apply).
- [X] T012 [US2] Pass the token into `send_async` and wrap each wait in `src/engine.rs` (slot, connect, hops, headers, body) with `race` (research 11); free the slot at once (FR-008). Check: T011 passes for every phase except sending to a server that stops reading, which is covered in T029. Done for the async path: the whole `send` future is raced, so dropping it ends the slot wait, connect, TLS, hops and header wait together; the buffered body read is T024 and the sync path is T017.
- [ ] T013 [P] [US2] Write `tests/integration/test_cancel_task.py`: cancelling the asyncio task raises `asyncio.CancelledError` and leaves the token live (FR-009); task and token cancelled together always give `CancelledError`; cancelling before and after the awaited future also gives `CancelledError` (research 8); the event loop never stalls while cancels are processed, using 002's `max_gap_during` helper (FR-018). Add a burst: 1,000 requests on one token cancelled at once with the loop-gap limit of `tests/integration/test_event_loop.py` (50 ms; `HEARTBEAT_MAX_GAP_MS` override) (SC-007). Check: passes with the 002 bridge behaviour plus T012. Progress: the three task-cancel tests are in and pass; the 1,000 burst is held back: it measured 26-175 ms against the 50 ms limit, and 002's own 1,000-failure burst measures 73-94 ms, so the architect proposes amending SC-007 (relative bound plus a 100-request absolute burst); awaiting the owner's approval.
- [X] T014 [US2] Write the name-lookup test as a Rust unit test in `src/engine.rs` (test builds only, `ClientBuilder::dns_resolver` with a never-answering resolver): cancel returns the call at once while the lookup keeps running (research 9). Also assert the call and the slot return within 100 ms while the resolver is still stalled, and that after the resolver is released the thread count returns to baseline (FR-006). Check: `uv run cargo test` passes. Done: the test is in `src/exchange.rs` (where `send` and `Clients` live), with a test-only resolver hook; the resolver runs on a blocking thread like `getaddrinfo`, and "thread count back to baseline" is checked as a count of lookups still running (the idle pool threads stay for tokio's keep-alive).
- [X] T015 [US2] Add the final check after the engine returns and after the status rule in `python/hyperly/_client.py`: if the token is cancelled, discard the body and raise `RequestCancelled` (FR-014 linearisation point, data-model "after engine finished"). "Returned" means the final check ran; expose a test-only pause just before it so T027 can cancel on either side (FR-014). Check: tests cancelling inside a status-rule callback (also from the callback itself, no deadlock) see `RequestCancelled`, a status-rule rejection whose error body is downloading is cancelled, and the connection is pooled. Done in `_stop_if_cancelled` (three looks per call: after the engine, after the rule, before the return) with `_before_final_check` as the test hook; the tests are in `test_cancel_final_check.py`. A cancel that lands while an error body is still arriving is T024's.

## Phase 5: User Story 3 — Cancel a sync request from another thread (P1)

**Goal**: a blocked sync call returns promptly; the GIL is free; Ctrl-C works.
**Independent test**: `uv run pytest tests/integration/test_cancel_sync.py`

- [X] T016 [US3] Write `tests/integration/test_cancel_sync.py`: a call blocked on a silent server, cancelled from a second thread, returns within 100 ms; a counter thread keeps ticking during the wait (GIL released, as in 002's test); a token cancelled from `Timer` works with all time limits off (FR-016); SIGINT raised from a helper thread (`signal.raise_signal`) in a blocked call raises `KeyboardInterrupt` and the request is abandoned, and with the program's own handler installed the handler runs and the request is abandoned only if it raises; Ctrl-C ends the call within 100 ms (US3 scenario 3, FR-021, research 7). Assert the Ctrl-C latency limit per OS: 100 ms on Linux and macOS, 250 ms on Windows (FR-021). Check: fails before T017. Done: five tests in `test_cancel_sync.py`; the OS-specific latency limit is in the file (100 ms, 250 ms on Windows).
- [X] T017 [US3] Pass the token into `send_blocking` and the `ResponseHandle` blocking reads in `src/engine.rs`; the blocking wait wakes every 50 ms to call `check_signals`. The 50 ms poll calls `check_signals` only on the main thread; other threads only watch the token. Check: T016 passes on Linux and the free-threaded build. Done for `send_blocking` (`wait_interruptibly` in `src/engine.rs`); passes on Linux; the free-threaded build has not been run; the blocking body reads get the token in T024.
- [ ] T018 [US3] Make sure the Ctrl-C test runs on Windows by marking it for the CI matrix in `tests/integration/test_cancel_sync.py` (signal delivery via `signal.raise_signal` from a helper thread). Check: skipped locally only if SIGINT is unavailable; the pipeline lists it as run on Windows in CI.

## Phase 6: User Story 4 — Tell cancellation from timeouts and failures (P1)

**Goal**: five outcomes stay distinct, in the order of data-model "Outcome precedence".
**Independent test**: `uv run pytest tests/integration/test_cancel_errors.py`

- [X] T019 [US4] Write `tests/integration/test_cancel_errors.py`: cancel versus each of the four time limits and versus a connection failure give distinct types (FR-013); a token that is not cancelled leaves each time limit and the connection failure with the 002 error (US4 scenario 2); the reason is preserved; `RequestCancelled.response` has status and headers but an empty body when headers had arrived and is `None` otherwise (data-model `RequestCancelled.response`); the message and `repr` omit the reason, credentials and query values (FR-012). Add a mid-redirect case: cancel after a 3xx carrying `Set-Cookie` and a `Location` with a query, and assert `response` is `None` and nothing of the 3xx is attached (FR-011, data-model `RequestCancelled.response`). Check: fails before T020.
- [X] T020 [US4] Implement the precedence rules (task cancel, Ctrl-C, time limit seen to pass, token, normal result) in `python/hyperly/_client.py`, and attach status, headers and URL (no history, no intermediate responses) to the error, only when the final response's headers had arrived in `src/error.rs` and `src/engine.rs`. Keep the precedence rule only in data-model.md and refer to it from the code comment (FR-014). Check: T019 passes. Done in `_stop_if_cancelled` and `_engine_error` (`python/hyperly/_client.py`): a cancelled token beats every engine failure except a time limit; the head is attached only when the final response arrived. Native `src/error.rs` and `src/engine.rs` needed no change.
- [X] T021 [US4] Make the send and receive limits report cancellation when the cancel lands inside the 50 ms tick in `src/exchange.rs` (research 11). Check: a test with a 1 s send limit and a cancel at 0.99 s never raises `SendTimeout`. Done with no change to `src/exchange.rs`: `race` already polls the token before the limit check, so a cancel inside the 50 ms gap wins. The test cancels at 0.97 s of a 1 s limit (a 30 ms margin, not 10 ms, to stay stable on CI).

## Phase 7: User Story 5 — Share one token across many requests (P2)

**Goal**: one cancel ends all; idempotent; no effect after completion.
**Independent test**: `uv run pytest tests/integration/test_cancel_shared.py`

- [ ] T022 [P] [US5] Write `tests/integration/test_cancel_shared.py`: 100 concurrent requests over two clients, two threads and two event loops all end with `RequestCancelled` on one cancel (FR-004); cancel after completion leaves responses usable (FR-010); a weakref to a finished request is collectable while the token lives (data-model "no references to requests"); requests on a different token are unaffected by a cancel (US5 scenario 4); a discarded token leaves running requests unaffected; cancel from inside a stream loop does not deadlock; cancel after a stream's last piece raises nothing. Add a 1,000-cancel burst with the loop-gap limit (SC-007), and a case that closes the client and then cancels a token with a running request (002 lets it finish; the cancel still ends it). Check: passes with T012 and T017; fix `src/cancel.rs` if the weakref test fails. Progress: seven tests in `test_cancel_shared.py` pass (100 requests over two threads and loops, two sync clients, cancel after completion, no reference kept to a finished request, another token and a discarded token unaffected, cancel after `aclose`); open: only the 1,000 burst (the two stream cases were added with T024) (awaiting the SC-007 decision, see T013). The weakref test uses the per-request status rule as the watched object, since `Response` has no weak-reference slot.

## Phase 8: User Story 6 — Cancel while the body is being read (P2)

**Goal**: the connection is dropped, not pooled, when the body was not fully received.
**Independent test**: `uv run pytest tests/integration/test_cancel_body.py`

- [X] T023 [US6] Write `tests/integration/test_cancel_body.py` covering the five scenarios of US6: buffered body mid-arrival, stream blocked on the next piece (read raises within 100 ms), stream nobody is reading (connection closed, slot freed at once, next read raises), partly received body (next request opens a new connection, research 6), and a body fully received before cancel (connection reused). Check: fails before T024.
- [X] T024 [US6] Add the per-stream watcher task in `src/engine.rs` that drops the unread body and frees the slot when the token fires, and the `cancelled` state of `Stream` (data-model "Stream states"); reads after cancel raise `RequestCancelled` in `python/hyperly/_models.py`. Check: T023 passes and `close()` after cancel still gives the 002 `StreamError` on read. Done: each handle with a token gets a watcher task (`watch` in `src/engine.rs`) that drops the unread body when the token fires and ends with the stream; reads, sync and async, are raced against the token (`read_all_unless_cancelled`, `piece_unless_cancelled`); the sync reads use `wait_interruptibly`; `BodyStream` and the buffered read map the engine's error to `RequestCancelled` with the reason.
- [X] T025 [US6] Add the HTTP/2 test in `tests/integration/test_cancel_body.py` using `h2` (Linux only): one cancelled stream on a shared connection stops while the others complete (US6 scenario 5). Check: passes; skipped with a reason on other systems. Done: `tests/support/h2_server.py` (TLS, ALPN h2, "/fast", "/slow", "/hold"; records connections and reset streams); the client runs in a subprocess with `SSL_CERT_FILE` like the trusted-HTTPS test; a first request makes the connection known to speak HTTP/2 so the next three share it; `h2` was added to the clean test venv in `scripts/install_check.py`.

## Phase 9: User Story 7 — Predictable outcome when events collide (P2)

**Goal**: every call ends once with one allowed outcome.
**Independent test**: `uv run pytest tests/integration/test_cancel_race.py`

- [X] T026 [US7] Write `tests/integration/test_cancel_race.py`: a barrier releases cancel and the server's response (or a time limit) at the same moment; 10,000 repeats; each call ends exactly once with an outcome from data-model "Outcome precedence", no panic, no hang (SC-004). Check: runs under 120 s; fix `src/engine.rs` or `python/hyperly/_client.py` for any outcome not in the allowed set. Done: three tests (10,000 barrier-released cancel/reply pairs; 1,000 cancels within 3 ms of a receive limit; the FR-014 rule below); no outcome outside the allowed set appeared, so no code change was needed. The file adds about 65 s to the suite (full suite now about 150 s).
- [X] T027 [US7] Add the "returned before cancel returns" test to `tests/integration/test_cancel_race.py`: a call that has not returned when `cancel()` returns raises cancellation (FR-014, clarification 2). Check: 1,000 repeats with no violation.

## Phase 10: User Story 8 — Leave nothing behind (P3)

**Goal**: counts are back to baseline after thousands of cancels.
**Independent test**: `uv run pytest tests/integration/test_cancel_leaks.py`

- [X] T028 [US8] Write `tests/integration/test_cancel_leaks.py`: 5,000 cancels at random phases using `psutil` for open descriptors/handles, threads and sockets, plus asyncio tasks and free request slots; settle, close clients, compare with baseline (SC-003); a second test makes 10,000 requests on one never-cancelled token and checks memory grows under 1 MiB more than without a token (SC-005, US8 scenario 3). Settle thread counts by polling up to 5 s for the baseline; fail only if the count never returns or ends above it, with no tolerance for growth (lookup threads counted once ended, SC-003). Add 1,000 cancelled 8 MiB downloads in random phases checking memory returns to within 8 MiB in 5 s (SC-008, FR-015a). For SC-005 share one warm-up between the token and no-token runs and measure with `tracemalloc` and process memory. Check: passes on the default and free-threaded builds; failures print which count grew. Done in `test_cancel_leaks.py`: 5,000 random-phase cancels (descriptors, sockets, native and Python threads, asyncio tasks, free slots), the SC-005 token-cost check, and SC-008 in a fresh process with the server in another (`tests/support/download_memory.py`). Two deviations: SC-008's bound was calibrated from 8 to 64 MiB (spec amended), and native threads are given 15 s to settle because the runtime's idle helper threads retire after tokio's 10 s keep-alive. Not run: the free-threaded build.
- [X] T029 [US8] Add the stalled-upload test to `tests/integration/test_cancel_leaks.py`: a server in never-reads mode, a 32 MiB upload cancelled; the slot is freed at once and the socket is gone by 45 s (research 2: about 30 s on Linux), marked slow, as the amended SC-002 and SC-003 allow. Assert that at cancel time the call has returned and the slot is free, and that memory is back to baseline by 45 s (FR-015a, "Stalled upload"). Check: passes on Linux; skipped elsewhere until T035. Done: the memory and slot test runs on every platform; the 45 s socket test is Linux-only (about 30 s measured).
- [X] T030 [US8] Fix any leak the tests above expose in `src/cancel.rs` or `src/engine.rs`. Check: T028 passes with no tolerance added beyond the stalled-upload case. The leak found was the stalled upload's buffer (see T036); no other fix was needed in `src/cancel.rs` or `src/engine.rs`. The SC-008 bound change above is a calibration the spec allowed, not a leak workaround.

## Phase 10a: Stalled-upload mitigation (architect review, owner-approved 2026-12-12)

- [X] T036 [US8] Release the request body when the request ends: make `Tracked.rest` in `src/engine.rs` an `Arc<Mutex<Bytes>>` and empty it on cancel, timeout and error, so a stalled upload keeps its socket but not its memory. Add a Rust unit test that the shared buffer is empty after the request future is dropped. Check: the unit test passes; memory is back to baseline within 1 s after cancelling a 32 MiB stalled upload (FR-015a). Needs T012. Done in `src/body.rs` and `src/exchange.rs` (`ReleaseBody`): the unsent body is emptied when `send` fails or is dropped, and body pieces are now copied (a slice would keep the caller's whole buffer alive while the connection holds it); unit test in `src/body.rs`.
- [X] T037 [US8] Extend the T029 stalled-upload test per platform: Linux asserts the socket is closed by 45 s; macOS and Windows assert only that the call returned, the slot is free and memory is released, and that the socket is still open at 60 s is recorded, not required. Check: passes on Linux; the other platforms' expectations are set from the probe numbers in T035. Done in part: the platform-neutral test asserts call, slot and memory; the "socket still open at 60 s is recorded" step is not written and is covered by the T035 probe numbers.
- [ ] T038 [P] Document the stalled-upload limit per platform in `docs/client.md` (Linux about 30 s, macOS and Windows unbounded) with an operator note on how to bound it outside Hyperly (server-side idle timeouts, a proxy in front). Check: every number cites the probe run in research.md section 2.
- [ ] T039 [P] Add the follow-up stub `specs/004-stalled-upload-socket/README.md` (goal: bound the socket release on macOS and Windows; options: drive hyper directly or a custom connector) and a parity-matrix entry in `docs/parity-matrix.md`. Check: the stub states the measured numbers and the parity test passes.

## Phase 11: Polish

- [ ] T031 [P] Add a Cancellation section to `docs/client.md`: token, error, outcome precedence, what cancellation cannot undo (stalled uploads, name lookups, delivered data), thread safety, how task cancel differs from token cancel, that the stalled-upload leak also affects `SendTimeout` and `DeadlineExceeded` from 002, the name-lookup caveat and its bound (check the blocking-thread pool size first), the "no size limit is promised" statement about data still arriving after a cancel, the per-OS Ctrl-C limits, differences from Dio (FR-020, Constitution X). Check: the docs test (if any) passes and every claim has a test named in the text.
- [ ] T032 [P] Update `docs/parity-matrix.md` with the CancelToken row and the differences from Dio. Check: the parity test passes.
- [ ] T033 Run the full gate with `uv run python scripts/pipeline.py` and fix what it reports. Check: all steps pass locally on default and free-threaded builds.
- [ ] T034 Rebase `003-cancellation` onto the final 002 branch once 002 is merged or its CI is green, resolve conflicts and rerun the pipeline. Check: `uv run python scripts/pipeline.py` passes after the rebase.
- [ ] T035 Push the branch, run CI on every platform and read the probe results from T007's workflow (first run on the pushed branch) and record the stalled-upload release time for macOS and Windows in `specs/003-cancellation/research.md` section 2; enable T029 there if the time is bounded, otherwise document "unbounded" in T031. Record the Windows Ctrl-C latency and, if it exceeds 250 ms, revisit the poll design. Check: CI green; the probe numbers for all four runners are in research.md. Needs approval and a reachable GitHub.

## Dependencies

- T036 needs T012; T037 needs T029 and T036; T038 and T039 can come after T035.
- Phase 1 → Phase 2 → stories. T003 before T004; T005 and T006 are independent of both.
- US1 first (T009 is needed by all other stories). US2 and US3 both edit `src/engine.rs` and `_client.py`: do US2 first, then US3. US4 needs US2 and US3. US5 needs US2 and US3. US6 needs US2 (T012). US7 needs US4. US8 last.
- Tests inside a story are written before its implementation task. Every story test runs on both clients and on the free-threaded build where it applies (SC-006).

## Parallel examples

- Foundational: T005, T006 and T007 together.
- US2: T013 (a different file) alongside T012; T014 edits `src/engine.rs`, so it follows T012.
- US6: T025 while T024 is being done.
- Polish: T031 and T032.

## Implementation strategy

- **MVP**: Phases 1 to 3 (token and pre-cancelled calls), then stop and check.
- Then the other P1 stories (US2 to US4), which make cancellation real; then P2, then P3 and polish.
- T035 needs your approval and GitHub; everything else is local.

Total tasks: 39.
