# Tasks: Core Client Behaviours

**Input**: Design documents from `/specs/002-core-client/` (plan, spec, research, data-model, contracts, quickstart)

**Tests**: included, because the constitution (VII) requires them. In each story the tests are written first and must fail before the code is written.

**Conventions**
- Work in the `002-core-client` worktree. After any Rust change run `uv run maturin develop` before pytest; `cargo` is at `~/.cargo/bin`.
- **Accept** is the runnable check that proves the task is done. **[P]**: different files from the other [P] tasks in the same block, with no dependency on an unfinished task.
- Constrained fields cite `data-model.md` and `Entity.field`; the rule text lives there. "Client settings" is abbreviated `CS`.
- Every behaviour applies to `Client` and `AsyncClient`; a test file covers both unless it says otherwise.

---

## Phase 1: Setup

- [X] T001 Add the dependency changes of plan Technical Context: tokio features `time` and `sync`; direct `hyper`, `http-body`, `bytes`, `tower-layer`, `tower-service` at the versions already in `Cargo.lock`. Compression features come later, in story 3. File: `Cargo.toml`. Accept: `cargo check` and `cargo deny check` exit 0, and `Cargo.lock` gains no new package.

---

## Phase 2: Foundational (blocks every story)

Only the shared send path and a test server that can see requests. Everything else belongs to a story.

- [X] T002 Extend the scripted server so it records method, path with query, header list and body bytes of every request, reads bodies by `Content-Length`, and can keep connections open (opt-in per server, default unchanged). File: `tests/support/server.py`, `tests/unit/test_test_server.py`. Accept: `uv run pytest tests/unit tests/integration` passes unchanged, plus a new self-check at `tests/unit/test_test_server.py` that sends two POSTs on one socket and sees both recorded.
- [X] T003 Replace `fetch` with a one-hop `send` that takes method, URL, header list (bytes values), optional body bytes and a total timeout, rejects a bad method or header before any I/O, and returns the response head with the body unread (research D-4, D-5). File: `src/exchange.rs`, `src/lib.rs`. Accept: `cargo test` passes, including cases for a bad method name and a header value containing CRLF.
- [X] T004 Replace `get_blocking`/`get_async` with `send_blocking`/`send_async` returning a `ResponseHandle` (status, headers, url, `read_all`, `read_all_async`, `close`), as in contracts/python-api.md Private engine contract; delete `fetch.rs`. File: `src/engine.rs`, `src/lib.rs`. Accept: `cargo clippy --release -- -D warnings` passes.
- [X] T005 Switch the stubs and `Client.get`/`AsyncClient.get` to the new engine calls with no public change. File: `python/hyperly/_native.pyi`, `python/hyperly/_client.py`. Accept: `uv run pytest tests` passes with no 001 test edited.

**Checkpoint**: 001 behaves as before on the new send path.

---

## Phase 3: User Story 1 - Send any request, with a body (P1) MVP

**Goal**: every method, base-URL-relative URLs, and bytes, text, JSON or form bodies.

**Independent test**: spec story 1 scenarios 1 to 5 against the recording server.


### Tests

- [X] T006 [P] [US1] Write tests for the seven methods and `request("PROPFIND", ...)`, and refusal of an empty or spaced method name. File: `tests/integration/test_methods.py`. Accept: `uv run pytest tests/integration/test_methods.py` collects and fails because the behaviour is missing.
- [X] T007 [P] [US1] Write tests for URL joining (spec FR-002): trailing and leading slashes, absolute override, `//host`, URL query kept, relative URL without base, bad base URL, user info becoming `Authorization`. File: `tests/unit/test_urls.py`. Accept: `uv run pytest tests/unit/test_urls.py` collects and fails because the behaviour is missing.
- [X] T008 [P] [US1] Write tests for the four body kinds, their default content types, an explicit content type winning, two bodies refused and unencodable JSON refused with no connection made. File: `tests/integration/test_bodies.py`. Accept: `uv run pytest tests/integration/test_bodies.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T009 [US1] Add `EncodingError` (subclass of `InvalidRequestError`). File: `src/error.rs`. Accept: `cargo test` passes and `hyperly._native.EncodingError.__module__ == "hyperly"`.
- [X] T010 [P] [US1] Relax the public-names test to require the 001 names as a subset (the exact match returns in Polish). File: `tests/packaging/test_public_names_match_contract.py`. Accept: `uv run pytest tests/packaging` passes
- [X] T011 [P] [US1] Create the settings module: the "not given" marker and `base_url` validation (data-model.md CS.base_url). File: `python/hyperly/_config.py`. Accept: `uv run pytest tests/unit/test_urls.py -k base` passes
- [X] T012 [US1] Build the final URL from base and request URL (spec FR-002). File: `python/hyperly/_build.py`. Accept: `uv run pytest tests/unit/test_urls.py` passes for the joining cases.
- [X] T013 [US1] Encode the body: exactly one of `content`, `text`, `json`, `data` (data-model.md Request.content), with default content types (spec FR-003); form values as plain strings for now. File: `python/hyperly/_build.py`, `tests/unit/test_build_body.py`. Accept: a new unit case per body kind in the same file passes.
- [X] T014 [US1] Add `request` and the `post`, `put`, `patch`, `delete`, `head`, `options` methods, passing method (data-model.md Request.method), URL (Request.url) and body through one shared code path; `get` uses it too. File: `python/hyperly/_client.py`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_methods.py tests/integration/test_bodies.py tests/unit` passes
- [X] T015 [US1] Document methods, URL rules and bodies and add or update its parity rows (methods, base URL, request bodies). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 1 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 4: User Story 2 - Defaults once, overrides per request (P1)

**Goal**: client and request headers and parameters with documented merging and serialization.

**Independent test**: spec story 2 scenarios 1 to 7; the merge table is checked row by row.


### Tests

- [X] T016 [P] [US2] Write table-driven tests for header and parameter merging, `None` removal, URL-query precedence (data-model.md Merge order) and unchanged client defaults across concurrent requests. File: `tests/unit/test_merge.py`. Accept: `uv run pytest tests/unit/test_merge.py` collects and fails because the behaviour is missing.
- [X] T017 [P] [US2] Write tests for query and form serialization (spec FR-010): each value type, the three list styles, nesting, `None` inside containers, percent-encoding, unsupported types. File: `tests/unit/test_query.py`. Accept: `uv run pytest tests/unit/test_query.py` collects and fails because the behaviour is missing.
- [X] T018 [P] [US2] Write tests for sending repeated headers, refusing bad header names and non-Latin-1 values, and base-origin scoping of client credential and named sensitive headers across two servers (spec FR-009, FR-011). File: `tests/integration/test_headers_wire.py`. Accept: `uv run pytest tests/integration/test_headers_wire.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T019 [US2] Add `headers`, `params`, `list_style` and `sensitive_headers` settings with their merge functions (data-model.md CS.headers, CS.params, CS.list_style, CS.sensitive_headers). File: `python/hyperly/_config.py`. Accept: `uv run pytest tests/unit/test_merge.py` passes
- [X] T020 [US2] Implement query serialization and use it for form bodies too. File: `python/hyperly/_build.py`. Accept: `uv run pytest tests/unit/test_query.py tests/unit/test_build_body.py` passes
- [X] T021 [US2] Accept scoped headers and a scope URL in `send`, adding them only when the target's scheme, host and port match. File: `src/exchange.rs`, `src/engine.rs`. Accept: `cargo test` passes with origin cases including default ports.
- [X] T022 [US2] Wire client constructor arguments and per-request overrides into the shared request path, splitting client headers into scoped and unscoped. File: `python/hyperly/_client.py`, `python/hyperly/_native.pyi`. Accept: `uv run pytest tests/unit tests/integration/test_headers_wire.py` passes
- [X] T023 [US2] Document the merge and serialization tables and add or update its parity rows (headers, query parameters, base options). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 2 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 5: User Story 3 - Read the response in the form needed (P1)

**Goal**: full response object, decoded forms, empty-body rules, body limit, compression.

**Independent test**: spec story 3 scenarios 1 to 5 and the FR-018 table.


### Spikes (research section 5), before the compression tasks

- [X] T024 [US3] Spike S3: enable reqwest features `gzip`, `brotli`, `zstd`, `deflate` and confirm `zstd-sys` builds on every CI target (musl through `scripts/musl.sh` locally; the rest through a CI run the owner approves). File: `Cargo.toml`, `specs/002-core-client/research.md`. Accept: `cargo deny check` passes and research.md has a "Spike S3 result" section per target.
- [X] T025 [US3] Spike S2: show that truncated and corrupt gzip, deflate, br and zstd bodies raise through reqwest's decoders and never end short; record the result. File: `specs/002-core-client/research.md`. Accept: research.md has a "Spike S2 result" section with pass or fail per encoding.

### Tests

- [X] T026 [P] [US3] Write tests for every response attribute, `data` per response type, charset decoding, and a bad JSON body raising only on `data`/`json()` (spec FR-012, FR-013). File: `tests/integration/test_response.py`. Accept: `uv run pytest tests/integration/test_response.py` collects and fails because the behaviour is missing.
- [X] T027 [P] [US3] Write the empty-body table test for 204, 205, 304, HEAD and zero-length 200, named `test_a11_empty_bodies`. File: `tests/integration/test_a11_empty_bodies.py`. Accept: `uv run pytest tests/integration/test_a11_empty_bodies.py` collects and fails because the behaviour is missing.
- [X] T028 [P] [US3] Write compression tests: each encoding, decoded-size limit, own `Accept-Encoding`, stacked and unknown encodings, HEAD headers kept, corrupt data (spec FR-017). Compressed samples are small fixed bytes committed in the support module, with the command that produced them, so no compression library is needed on 3.13. File: `tests/integration/test_compression.py`, `tests/support/compressed.py`. Accept: `uv run pytest tests/integration/test_compression.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T029 [US3] Add `DecodingError`. File: `src/error.rs`. Accept: `cargo test` passes and the class is a `HyperlyError`.
- [X] T030 [US3] Expose `reason`, `method` and `sent_headers` on the handle (research D-9), skip reading for HEAD, 204, 205 and 304, and accept an optional body limit in `read_all` (data-model.md CS.max_body_size). File: `src/engine.rs`, `src/exchange.rs`. Accept: `uv run pytest tests/integration/test_body_limit.py tests/integration/test_empty_body.py` passes
- [X] T031 [US3] Add a second, non-decoding reqwest client used for HEAD and for requests carrying their own `Accept-Encoding` (research D-3), and map decoder failures to `DecodingError`. File: `src/engine.rs`, `src/error.rs`. Accept: `uv run pytest tests/integration/test_compression.py` passes apart from cases needing the Python layer.
- [X] T032 [US3] Build `Request` (data-model.md Request.headers, redacted `repr`) and the new `Response` with `reason_phrase`, `url`, `elapsed`, `request`, empty `history`, `encoding`, `content`, `text`, `json()`, `data`. File: `python/hyperly/_models.py`. Accept: `uv run mypy python` passes.
- [X] T033 [US3] Add `response_type` and `max_body_size` settings (data-model.md CS.response_type values `json`, `text`, `bytes` here; CS.max_body_size) and build responses from the handle, timing `elapsed`. File: `python/hyperly/_config.py`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_response.py tests/integration/test_a11_empty_bodies.py tests/integration/test_compression.py` passes
- [X] T034 [US3] Document the response object, empty-body table and compression and add or update its parity rows (response object, response types, compression). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 3 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 6: User Story 4 - Tell failures apart (P1)

**Goal**: status rules and one structured error tree without secrets.

**Independent test**: spec story 4 scenarios; one fixture per error class.


### Tests

- [X] T035 [P] [US4] Write tests for the default (nothing raised), custom rules, `raise_for_status()`, `receive_error_body=False`, an oversized error body and a rule that raises (spec FR-019, FR-020). File: `tests/integration/test_status.py`. Accept: `uv run pytest tests/integration/test_status.py` collects and fails because the behaviour is missing.
- [X] T036 [P] [US4] Write tests that DNS, connection, TLS, bad-argument and status failures each give their own class (redirect, timeout, stream and closed errors are tested in their own stories), 001 `except` clauses still match, and no message or `repr` contains a password, token, query value or header value. File: `tests/integration/test_error_taxonomy.py`. Accept: `uv run pytest tests/integration/test_error_taxonomy.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T037 [US4] Add `StatusError` and `TlsError` (subclass of `ConnectError`), finding a `rustls::Error` in the source chain (research D-8). File: `src/error.rs`. Accept: `cargo clippy --release -- -D warnings` passes, and the TLS case of `tests/integration/test_error_taxonomy.py` (the 001 self-signed server) passes once T040 is in.
- [X] T038 [P] [US4] Add `validate_status` and `receive_error_body` settings (data-model.md CS.validate_status, CS.receive_error_body). File: `python/hyperly/_config.py`. Accept: `uv run mypy python` passes.
- [X] T039 [P] [US4] Add `raise_for_status()` and give errors `request` and `response` attributes (data-model.md Error.request, Error.response, Error.category, Error.host, Error.message). File: `python/hyperly/_models.py`, `python/hyperly/_native.pyi`. Accept: `uv run mypy python` passes.
- [X] T040 [US4] Apply the rule between head and body, attach the request to every error raised during a call (network errors included), read or skip the error body, always close the handle, and export the new classes. File: `python/hyperly/_client.py`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_status.py tests/integration/test_error_taxonomy.py` passes
- [X] T041 [US4] Document status handling and the error tree, noting the difference from Dio and add or update its parity rows (validateStatus, receiveDataWhenStatusError, exceptions). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 4 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 7: User Story 5 - Bound each phase (P2)

**Goal**: separate connect, send, receive and total limits with their own errors.

**Independent test**: spec story 5 scenarios against servers that stall at each phase.

- [X] T042 [US5] Spike S1: run the connector hook and send-progress body over HTTPS with HTTP/2, including several requests waiting on one connecting socket; record what the connect limit covers. File: `specs/002-core-client/research.md`. Accept: research.md has a "Spike S1 result" section; if the connect limit misses waiters, the section names the fix and the tasks below are updated.

### Tests

- [X] T043 [US5] Add stall modes to the test server: accept TCP but never answer the TLS handshake (a portable way to stall the connect phase, no certificate needed), stop reading the body, stop mid-body, trickle. File: `tests/support/server.py`, `tests/unit/test_test_server.py`. Accept: `uv run pytest tests/unit/test_test_server.py` passes with one case per mode.
- [X] T044 [US5] Write tests for each limit and its error (32 MiB body for send), per-request override of one limit, `None` turning it off, a bodyless request having no send phase, an early response, and firing within 500 ms (SC-006). File: `tests/integration/test_timeouts.py`. Accept: `uv run pytest tests/integration/test_timeouts.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T045 [P] [US5] Add `ConnectTimeout`, `SendTimeout`, `ReceiveTimeout`, `DeadlineExceeded` under `TimeoutError`, category `timeout`. File: `src/error.rs`. Accept: `cargo test` passes and `test_error_hierarchy` still passes.
- [X] T046 [P] [US5] Write the connector hook: a `tower` layer applying a task-local connect limit and recording whether a connect is in progress (research D-1). File: `src/connect.rs`, `src/lib.rs`. Accept: `cargo test` shows it runs for a new connection, not for a reused one, and times out a slow one.
- [X] T047 [P] [US5] Write the request body that yields 64 KiB pieces, keeps `Content-Length` and records the time of the last pull. File: `src/body.rs`, `src/lib.rs`. Accept: `cargo test` shows exact size hint and progress updates.
- [X] T048 [US5] Run the four limits around one hop: total deadline, connect via the hook, send watchdog, receive until the head; install the hook on both reqwest clients and use none of reqwest's timeouts. File: `src/exchange.rs`, `src/engine.rs`. Accept: `uv run pytest tests/integration/test_timeouts.py` passes for connect, send and head cases.
- [X] T049 [US5] Apply the receive limit and the deadline to each body read. File: `src/engine.rs`. Accept: `uv run pytest tests/integration/test_timeouts.py` passes for mid-body and trickle cases.
- [X] T050 [US5] Add the four timeout settings and overrides, with buffered defaults (data-model.md CS.timeout, CS.connect_timeout, CS.send_timeout, CS.receive_timeout). File: `python/hyperly/_config.py`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_timeouts.py tests/unit` passes
- [X] T051 [US5] Document the timeout table and the send-limit blind spot and add or update its parity rows (timeouts). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 5 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 8: User Story 6 - Follow redirects safely (P2)

**Goal**: engine-side redirects with history and no credential leaks.

**Independent test**: spec story 6 scenarios with two local origins and one HTTPS origin.


### Tests

- [X] T052 [P] [US6] Write tests for follow, disable, maximum, history, missing or non-HTTP `Location`, a redirect loop raising `RedirectError`, a status rule not applied to followed hops, and the method and body rule for each of 301, 302, 303, 307, 308 (spec FR-026, FR-027). File: `tests/integration/test_redirects.py`. Accept: `uv run pytest tests/integration/test_redirects.py` collects and fails because the behaviour is missing.
- [X] T053 [P] [US6] Write security tests: credential, named and client-scoped headers across origins and back again, the allow switch, https-to-http refusal and opt-in, user info in `Location`, no `Referer` (spec FR-028, FR-029). Cases needing a trusted HTTPS origin run on Linux only and are skipped elsewhere; T056 covers the downgrade rule on every platform. File: `tests/integration/test_redirect_security.py`. Accept: `uv run pytest tests/integration/test_redirect_security.py` collects and fails because the behaviour is missing.
- [X] T054 [P] [US6] Replace the 001 never-follow test with one that passes `follow_redirects=False`. File: `tests/integration/test_redirect_not_followed.py`. Accept: the file fails only because the argument does not exist yet.

### Implementation

- [X] T055 [US6] Add `RedirectError` carrying `history` (data-model.md Error.history). File: `src/error.rs`. Accept: `cargo test` passes.
- [X] T056 [US6] Write the pure hop rules: resolve `Location`, next method and body, headers to drop, downgrade check. File: `src/redirect.rs`, `src/lib.rs`. Accept: `cargo test` has a case per row of spec FR-027 to FR-029.
- [X] T057 [US6] Loop over hops in the engine: record each hop (data-model.md Redirect.status_code, Redirect.url, Redirect.location), restart the per-hop limits under one deadline, drain intermediate bodies up to 64 KiB, expose `history`. File: `src/redirect.rs`, `src/engine.rs`. Accept: `uv run pytest tests/integration/test_redirects.py` passes apart from cases needing the Python layer.
- [X] T058 [US6] Add the redirect settings (data-model.md CS.follow_redirects, CS.max_redirects, CS.allow_https_downgrade, CS.allow_cross_origin_auth), the `Redirect` type and `Response.history`. File: `python/hyperly/_config.py`, `python/hyperly/_models.py`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_redirects.py tests/integration/test_redirect_security.py tests/integration/test_redirect_not_followed.py` passes
- [X] T059 [US6] Document redirect rules, the 307/308 body warning and the changed default and add or update its parity rows (redirects). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 6 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 9: User Story 7 - Stream large responses (P2)

**Goal**: piece-by-piece reading with bounded memory.

**Independent test**: spec story 7 scenarios and SC-005.


### Tests

- [X] T060 [P] [US7] Write tests for head-before-body, bytes, text and line iteration, early exit, exception in the block, mid-stream disconnect, reread errors, stream without a block, status rule on entry, the default size cap on a rejected stream's error body, `raise_for_status()` on an open stream reading nothing, and empty bodies. File: `tests/integration/test_streaming.py`. Accept: `uv run pytest tests/integration/test_streaming.py` collects and fails because the behaviour is missing.
- [X] T061 [P] [US7] Write the memory and backpressure test: 1 GiB plain and gzip, a pausing reader, under 32 MiB extra, server bytes sent stay bounded (SC-005). File: `tests/integration/test_stream_memory.py`. Accept: `uv run pytest tests/integration/test_stream_memory.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T062 [US7] Add `StreamError`. File: `src/error.rs`. Accept: `cargo test` passes.
- [X] T063 [US7] Add `read_chunk` and `read_chunk_async` to the handle, with the optional running limit, receive limit per read and the deadline. File: `src/engine.rs`. Accept: `cargo clippy --release -- -D warnings` passes.
- [X] T064 [US7] Add the iteration methods, incremental text and line decoding, body states (data-model.md Response body states) and `close`/`aclose`. File: `python/hyperly/_models.py`, `tests/unit/test_decoding.py`. Accept: unit cases for multi-byte characters and CRLF split across pieces pass.
- [X] T065 [US7] Add `stream()` (status rule on entry, capped error body, spec FR-020) and the `stream` response type with its defaults (data-model.md CS.response_type, CS.timeout, CS.connect_timeout, CS.receive_timeout, CS.max_body_size). File: `python/hyperly/_config.py`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_streaming.py tests/integration/test_stream_memory.py` passes
- [X] T066 [US7] Document streaming, its defaults and when to close and add or update its parity rows (streaming). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 7 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 10: User Story 8 - Reuse connections and shut down cleanly (P3)

**Goal**: request cap, pool settings and defined close behaviour.

**Independent test**: spec story 8 scenarios, SC-007 and SC-008.


### Tests

- [X] T067 [P] [US8] Write tests for one connection over 100 GET requests, at most 10 in progress for 200 concurrent, slot release by streams, connect limit while waiting, reuse off, a server closing an idle connection never causing a POST to be sent twice, HEAD using its own pool, and the four pool settings' validation. File: `tests/integration/test_pool.py`. Accept: `uv run pytest tests/integration/test_pool.py` collects and fails because the behaviour is missing.
- [X] T068 [P] [US8] Write close tests: new requests refused with `ClientClosedError` (still a `HyperlyError`), waiters fail at once, requests and streams in progress finish, context managers. File: `tests/integration/test_close.py`. Accept: `uv run pytest tests/integration/test_close.py` collects and fails because the behaviour is missing.

### Implementation

- [X] T069 [US8] Add `ClientClosedError` and raise it for a closed client. File: `src/error.rs`. Accept: `cargo test` passes and `tests/integration/test_client_lifecycle.py` still passes.
- [X] T070 [US8] Add the per-client semaphore: permit held by the handle, wait counted in the connect limit and deadline, semaphore closed on `close`. File: `src/engine.rs`. Accept: `cargo test` passes with a release-on-drop case.
- [X] T071 [US8] Take `max_requests`, `max_idle_per_host`, `idle_timeout` and reuse-off in the engine constructor. File: `src/engine.rs`, `src/exchange.rs`. Accept: `cargo clippy --release -- -D warnings` passes.
- [X] T072 [US8] Add the pool settings (data-model.md CS.max_requests, CS.max_idle_per_host, CS.idle_timeout, CS.reuse_connections). File: `python/hyperly/_config.py`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`. Accept: `uv run pytest tests/integration/test_pool.py tests/integration/test_close.py tests/integration/test_client_lifecycle.py` passes
- [X] T073 [US8] Document pool defaults, close behaviour and the waiting-forever case and add or update its parity rows (connection pool, close). File: `docs/client.md`, `docs/parity-matrix.md`. Accept: every default and failure mode of story 8 appears in the guide, each parity row names its test file, and its examples run.

---

## Phase 11: Polish and cross-cutting

- [X] T074 [P] Add a test that cancels a task waiting in each of slot wait, connect, TLS handshake, send, head wait and body read, then reuses the client (spec FR-032). The name-lookup phase cannot be stalled without a resolver hook (addendum A-15, later feature); say so in the file. File: `tests/integration/test_task_cancel.py`. Accept: `uv run pytest tests/integration/test_task_cancel.py` passes
- [X] T075 [P] Extend the thread test to mixed methods, bodies and streams on one shared client, run on free-threaded 3.14t too (FR-033). File: `tests/integration/test_threads.py`. Accept: `PIPELINE_PYTHON=3.14t uv run python scripts/pipeline.py` passes.
- [X] T076 [P] Extend the leak test to 1,000 mixed requests with failures and abandoned streams (SC-008). File: `tests/integration/test_cleanup.py`. Accept: `uv run pytest tests/integration/test_cleanup.py` passes
- [X] T077 [P] Run one scenario list through both clients and compare results (SC-002). File: `tests/integration/test_sync_async_parity.py`. Accept: `uv run pytest tests/integration/test_sync_async_parity.py` passes
- [X] T078 [P] Make the public-names test match the 002 contract exactly, listing every exported class there. File: `tests/packaging/test_public_names_match_contract.py`, `specs/002-core-client/contracts/python-api.md`. Accept: `uv run pytest tests/packaging` passes
- [X] T079 [P] Point the 001 behaviour reference to the new guide and remove statements it contradicts (redirects, decompression, proxies unchanged). File: `docs/walking-skeleton.md`. Accept: no sentence in the old file contradicts `docs/client.md`.
- [X] T080 [P] Add the quickstart example as a test, in 10 lines or fewer (SC-001). File: `tests/integration/test_quickstart.py`, `specs/002-core-client/quickstart.md`. Accept: `uv run pytest tests/integration/test_quickstart.py` passes
- [X] T081 Run the full pipeline and walk quickstart.md's story table. File: `specs/002-core-client/quickstart.md`. Accept: `uv run python scripts/pipeline.py` passes and every row of the table has a passing test.
- [X] T082 Investigate the intermittent 001 event-loop gap on macOS (146 ms against 50 ms on arm64, Python 3.15) and fix it or record an explicit exception. File: `specs/002-core-client/research.md`. Accept: research.md states the cause and fix, or the exception and its owner's approval.
- [ ] T083 Run the full CI matrix on the branch (needs the owner's approval to push). File: `.github/workflows/ci.yml`. Accept: every job is green, macOS included; failures are fixed or recorded in research.md.

---

## Dependencies and order

Setup → Foundational → US1 → US2 → US3 → US4 → US5 → US6 → US7 → US8 → Polish.

- US1 to US4 (P1) share `_client.py`, so they run in order. Each is testable on its own once the ones before it are in.
- US5 comes before US6 and US7, which reuse its per-hop and per-read limits.
- US6 and US7 are independent of each other apart from shared files (`engine.rs`, `_client.py`, `_models.py`).
- US8 comes last: its cap wraps streams (US7) and redirect hops (US6).
- Tasks in different stories that edit the same file are never run at the same time.

## Parallel examples

Within each story, the [P] test files can be written together, for example:
- US1: the method, URL and body tests.
- US3: the response, empty-body and compression tests.
- US5: the new error classes, the connector hook and the progress body (three different files).
- Polish: the cancel, thread, leak, parity and packaging tests.

## Implementation strategy

- **MVP**: Setup, Foundational and US1: a client that can call a real JSON API. Stop and check it.
- Then the other P1 stories (US2 to US4), which make it usable day to day.
- Then P2 (US5 to US7) and P3 (US8). Run spike S1 before starting US5, and S3 then S2 before compression.

Total tasks: 83.

## Phase 12: Convergence

- [X] T084 Attach the response and request to the decoding error raised by `json()` and `data`, with a test, in `python/hyperly/_models.py` per US3/AC4 (contradicts)
- [X] T085 Keep client-level credential headers on the base URL's origin when a redirect is followed with `allow_cross_origin_auth=True`, or have the owner reword the rule, with a test, in `src/redirect.rs` and `src/exchange.rs` per FR-011, FR-028 (contradicts)
- [X] T086 Raise the deadline error on a body read made after the total deadline has passed, even when the data is already buffered, with a test, in `src/exchange.rs` per FR-024, SC-006 (partial)
- [X] T087 Stop large request bodies stalling the event loop while they are copied (33 ms measured for 32 MiB), with a test, in `src/engine.rs` per FR-032 (partial)
- [X] T088 Meet the 32 MiB streaming memory bound for zstd and add brotli and deflate memory tests, or have the owner narrow the criterion, in `tests/integration/test_stream_memory.py` per SC-005 (partial)
- [X] T089 Have the owner amend "use one connection" to allow a spare connection, matching research.md "A second connection", in `specs/002-core-client/spec.md` per SC-007, US8/AC1 (contradicts)
- [X] T090 Give the over-long-line error its host and request, in `python/hyperly/_models.py` per FR-021 (partial)
- [X] T091 Make `buffered`, `stream` and `status_rule` private on `Response`, or add them to `specs/002-core-client/contracts/python-api.md`, in `python/hyperly/_models.py` per plan: public API contract (unrequested)
