# Tasks: Walking Skeleton

**Input**: Design documents in `specs/001-walking-skeleton/` (plan.md, spec.md, research.md, data-model.md, contracts/python-api.md, quickstart.md)

**Prerequisites**: plan.md, spec.md

**Tests**: INCLUDED (FR-019, constitution VII). Within each story, write the tests first and watch them fail.

**Organization**: grouped by user story. Foundational work is limited to a native module that builds and imports; everything else lives in the first story that needs it.

## Format: `- [ ] T### [P?] [US#?] Description. File: path. Accept: check`

- **One concern per task**, small enough for one sitting, one primary file path.
- **Accept** is the explicit, runnable check that proves the task is done. Checks that need a Rust toolchain are run by the implementer; none were run when this list was written.
- **[P]**: parallel-safe (different file, no dependency on an unfinished task). Tasks that touch the same file are never [P].
- Constrained fields cite `data-model.md` and `Entity.field`; the rule text lives there.


---

## Phase 1: Setup

Fix names, versions and tooling. No code yet.

- [X] T001 Create the Rust crate manifest: crate `hyperly-engine`, `cdylib`, `publish = false`, `rust-version = "1.85"`, deps `pyo3 0.30.1` (`extension-module`), `pyo3-async-runtimes 0.30.0` (`tokio-runtime`), `tokio 1.54` (`rt-multi-thread`), `reqwest 0.13.5` (`default-features = false`, features `rustls`, `http2`) per research D-1, D-5. File: `Cargo.toml`. Accept: `cargo metadata --no-deps --format-version 1` exits 0 and lists the crate as `cdylib`; the first `cargo check` also confirms the feature names `extension-module` and `tokio-runtime` exist (fix the names here if not).
- [X] T002 Create the Python project file: maturin 1.16 backend, `requires-python = ">=3.13"`, `module-name = "hyperly._native"`, `python-source = "python"`, empty runtime `dependencies`. File: `pyproject.toml`. Accept: `python -c "import tomllib;d=tomllib.load(open('pyproject.toml','rb'));assert d['project']['requires-python']=='>=3.13' and d['project']['dependencies']==[]"` exits 0.
- [X] T003 Add to the same file a `dev` dependency group (pytest, pytest-asyncio, trustme, psutil, ruff, mypy) and tool settings: ruff defaults, mypy `strict = true`, pytest `asyncio_mode = "auto"`. File: `pyproject.toml`. Accept: `uv sync --group dev` succeeds and `ruff --version`, `mypy --version`, `pytest --version` all run.

---

## Phase 2: Foundational (blocks every story)

The smallest thing every story needs: a native module that builds and imports. Everything else lives in the story that first needs it.

- [X] T004 Create a minimal `#[pymodule] _native` exposing `__version__` from `env!("CARGO_PKG_VERSION")`; do not set `gil_used` (research D-2). File: `src/lib.rs`. Accept: `cargo check` exits 0.
- [X] T005 Create the package entry point that imports `_native` and defines `__all__ = []`. File: `python/hyperly/__init__.py`. Accept: `python -m py_compile python/hyperly/__init__.py` exits 0.
- [X] T006 Build and install the extension into a fresh virtual environment with `maturin develop`. File: (no file; command run). Accept: In that venv `python -c "import hyperly, hyperly._native as n; print(n.__version__)"` prints a version and exits 0.

**Checkpoint**: native module builds and imports. Stories may start.


---

## Phase 3: Risk spikes (parallel track, not a story)

Early checks that decide later design. Start them at the beginning and run them alongside the stories; results go to `research.md`. They block only the CI work in User Story 7.

- [X] T007 Spike A (research D-3): prove maturin emits the `abi3-py313` wheel, the `cp314t` wheel and the `abi3t-py315` (or fallback `cp315t`) wheel from this crate; record the exact settings and invocations. File: `specs/001-walking-skeleton/research.md`. Accept: The file has a "Spike A result" section listing the settings and the produced wheel filenames.
- [X] T008 Spike C (research D-7): add a throwaway workflow that compiles the crate on macOS x86_64, macOS arm64, Windows x86_64 (prebuilt NASM) and Windows arm64 (clang-cl), and record the outcomes. File: `specs/001-walking-skeleton/research.md`. Accept: The file has a "Spike C result" section with pass or fail per target and the workflow run links.

**Checkpoint**: both outcomes recorded; revisit research D-3 or D-7 if either failed.


---

## Phase 4: User Story 1 - Install from a built wheel and import (P1) 🎯 MVP

**Goal**: a wheel installs into a clean environment and imports with a version and only intended public names.

**Independent Test**: build the wheel, install it in a fresh venv, run `import hyperly; print(hyperly.__version__)`.

- [X] T009 [P] [US1] Test: from the installed wheel, import emits no warnings, `__version__` is a non-empty string, and every name in `__all__` resolves with `getattr`. File: `tests/packaging/test_install_import.py`. Accept: Fails before the version task, passes after it; run via the install-check script against the wheel.
- [X] T010 [P] [US1] Test: `_native` is not in `__all__`, and every public class has `__module__` starting with `hyperly` but not `hyperly._native`. File: `tests/packaging/test_public_surface.py`. Accept: Passes against the installed wheel (vacuously true while `__all__` is empty; stays meaningful as names are added).
- [X] T011 [P] [US1] Test: installing the wheel with a real Python 3.12 interpreter (`python3.12 -m pip install <wheel>`) exits non-zero with a clear refusal (`Requires-Python` or `not a supported wheel`) and never installs a module that fails at import. File: `tests/packaging/test_refuse_old_python.py`. Accept: Passes when a 3.12 interpreter is available (`uv python install 3.12` in CI); skipped with a reason otherwise.
- [X] T012 [P] [US1] Test: on a free-threaded interpreter `sys._is_gil_enabled()` is still `False` after `import hyperly`; skipped on GIL builds. File: `tests/packaging/test_free_threaded_gil.py`. Accept: Skipped on a GIL build; passes on a 3.14t build.
- [X] T013 [US1] Ship the typing marker (empty file) and confirm maturin includes it. File: `python/hyperly/py.typed`. Accept: `unzip -l target/wheels/*.whl` lists `hyperly/py.typed`.
- [X] T014 [US1] Make `hyperly.__version__` come from installed package metadata via `importlib.metadata.version("hyperly")`. File: `python/hyperly/__init__.py`. Accept: T009 passes against the installed wheel.
- [X] T015 [US1] Create the install-check script: given a wheel path and pytest paths, create a fresh venv, install the wheel, run pytest there, and exit with pytest's code. File: `scripts/install_check.py`. Accept: `python scripts/install_check.py target/wheels/<wheel> tests/packaging` exits 0 and the output shows `hyperly.__file__` inside the new venv's `site-packages`.

**Checkpoint**: T009, T010, T011 pass; T012 passes on 3.14t.


---

## Phase 5: User Story 2 - Synchronous GET (P1)

**Goal**: `Client.get(url)` returns status, headers and raw body.

**Independent Test**: GET a scripted endpoint and compare status, headers and body bytes exactly.

- [X] T016 [US2] Create the scripted stdlib HTTP server (threaded, random loopback port, start/stop, configurable status, headers and body). File: `tests/support/server.py`. Accept: `python -c` snippet starts it, `urllib.request.urlopen` returns the configured status, header and body, and it stops cleanly.
- [X] T017 [US2] Extend the server with: duplicate and mixed-case response headers, binary body, empty body for 204, 205, 304 and for zero-length 200, and a 302 with `Location`. File: `tests/support/server.py`. Accept: Raw-socket probes show each behaviour on the wire (two `Set-Cookie` lines, `Content-Length: 0`, status 302 with `Location`).
- [X] T018 [US2] Create the fixture that starts and stops the server per test session and exposes `base_url`. File: `tests/conftest.py`. Accept: A one-line test using the fixture passes.
- [X] T019 [P] [US2] Test `Headers`: case-insensitive lookup, `get_all` keeps duplicates in received order, repeated names join with `, `, latin-1 values never raise (data-model.md Headers). File: `tests/unit/test_headers.py`. Accept: Fails before the Headers task, passes after.
- [X] T020 [P] [US2] Test: GET of a 200 with known headers and body returns equal status, equal headers (any casing) and byte-identical body, including a non-UTF-8 binary body and a non-UTF-8 header value. File: `tests/integration/test_sync_get.py`. Accept: Fails before the Client task, passes after.
- [X] T021 [P] [US2] Test: 404 and 500 responses are returned with their status and body and raise nothing (FR-007). File: `tests/integration/test_sync_non2xx.py`. Accept: Fails before the Client task, passes after.
- [X] T022 [P] [US2] Test: a 302 is returned as-is with its `Location` header and the server log shows exactly one request (FR-012). File: `tests/integration/test_redirect_not_followed.py`. Accept: Fails before the Client task, passes after.
- [X] T023 [P] [US2] Tests `test_empty_body_204`, `test_empty_body_205`, `test_empty_body_304` and `test_empty_body_zero_length_200`: `content == b""` (addenda A-11, constitution VI). File: `tests/integration/test_empty_body.py`. Accept: Fails before the Client task, passes after.
- [X] T024 [US2] Implement `Headers`, a read-only case-insensitive multi-value mapping (data-model.md Headers). File: `python/hyperly/_models.py`. Accept: T019 passes.
- [X] T025 [US2] Add `Response` with `status_code` and `content` (data-model.md Response.status_code, Response.content) and `headers: Headers`. File: `python/hyperly/_models.py`. Accept: `Response(200, Headers([]), b"")` constructs and exposes the three attributes (type-checks under mypy strict).
- [X] T026 [US2] Define only `HyperlyError` and `TransportError(HyperlyError)` as exception classes and register them in the module (`data-model.md` Library errors; the rest arrive in US4). File: `src/error.rs`. Accept: `python -c "from hyperly._native import HyperlyError, TransportError; assert issubclass(TransportError, HyperlyError)"` exits 0.
- [X] T027 [US2] Implement the process-wide lazily created multi-thread Tokio runtime accessor. File: `src/runtime.rs`. Accept: `cargo test runtime_is_singleton` passes (unit test in the file calls the accessor twice and compares addresses).
- [X] T028 [US2] Implement `build_client()`: `redirect::Policy::none()`, `no_proxy()`, `pool_max_idle_per_host(16)`, `pool_idle_timeout(30 s)`, rustls (research D-5). File: `src/fetch.rs`. Accept: `cargo test build_client_succeeds` passes.
- [X] T029 [US2] Implement `fetch(client, url, timeout)`: issue the GET, return status, header pairs (names ASCII, values latin-1) and the full body via a `chunk()` loop; map every failure to `TransportError` for now. File: `src/fetch.rs`. Accept: `cargo check` exits 0; exercised end-to-end by the Engine task.
- [X] T030 [US2] Implement `Engine` pyclass with `get_blocking(url, timeout, max_body_size)` that calls `fetch` inside `Python::detach` around `runtime.block_on`; register it in the module (`max_body_size` accepted but ignored until US4). File: `src/engine.rs`. Accept: `python -c` snippet against the test server returns `(200, [...], b"...")`.
- [X] T031 [US2] Add `Engine` and the two exceptions to the stubs. File: `python/hyperly/_native.pyi`. Accept: `mypy --strict python/hyperly/_native.pyi` exits 0.
- [X] T032 [US2] Implement `Client.get(url, *, timeout=30.0, max_body_size=64 MiB)` that calls the engine and builds a `Response`. File: `python/hyperly/_client.py`. Accept: `Client().get(server_url).status_code == 200` in a REPL.
- [X] T033 [US2] Export `Client`, `Response`, `Headers`, `HyperlyError`, `TransportError` in `__all__`. File: `python/hyperly/__init__.py`. Accept: T020, T021, T022, T023 all pass against the installed wheel (via the install-check script).

**Checkpoint**: sync GET works from an installed wheel.


---

## Phase 6: User Story 3 - Asynchronous GET (P1)

**Goal**: `await AsyncClient.get(url)` returns the same result as the sync call.

**Independent Test**: await a GET on the same endpoint as US2 and compare with the sync result.

- [X] T034 [P] [US3] Test: for the same endpoint, async status, headers and content equal the sync result. File: `tests/integration/test_async_get.py`. Accept: Fails before the AsyncClient task, passes after.
- [X] T035 [P] [US3] Test: 20 concurrent `asyncio.gather` GETs to 20 different paths each return the response for their own path (no cross-contamination). File: `tests/integration/test_async_concurrent.py`. Accept: Fails before the AsyncClient task, passes after.
- [X] T036 [P] [US3] Test: a `ContextVar` set before `await client.get(...)` has the same value after it (addenda A-4, research D-8). File: `tests/integration/test_contextvars.py`. Accept: Fails before the AsyncClient task, passes after.
- [X] T037 [US3] Add `get_async` using `pyo3_async_runtimes::tokio::future_into_py` over the same `fetch` core. File: `src/engine.rs`. Accept: `asyncio.run(main())` with `async def main(): return await Engine().get_async(url, 5.0, 1<<26)` returns the same tuple as `get_blocking`.
- [X] T038 [US3] Add `get_async` to the stubs. File: `python/hyperly/_native.pyi`. Accept: `mypy --strict python/hyperly/_native.pyi` exits 0.
- [X] T039 [US3] Implement `AsyncClient.get(...)` with the same signature and defaults as `Client.get`. File: `python/hyperly/_client.py`. Accept: `asyncio.run(AsyncClient().get(server_url))` returns a `Response` with status 200.
- [X] T040 [US3] Export `AsyncClient` in `__all__`. File: `python/hyperly/__init__.py`. Accept: T034, T035, T036 pass against the installed wheel.

**Checkpoint**: async GET works; US1-US3 together are the MVP.


---

## Phase 7: User Story 4 - Failures surface as Python exceptions (P2)

**Goal**: every failure is a catchable `hyperly` exception with a useful message.

**Independent Test**: trigger each failure against the scripted endpoint or an unusable address, sync and async.

- [X] T041 [US4] Extend the server with: delay before headers, accept-then-silence, and body then abrupt close (truncation). File: `tests/support/server.py`. Accept: Raw-socket probes show each behaviour (headers arrive after the delay; no bytes after accept; connection closes before `Content-Length` bytes).
- [X] T042 [P] [US4] Test (sync and async): unresolvable host raises `DnsError`. File: `tests/integration/test_error_dns.py`. Accept: Fails before the mapping task, passes after.
- [X] T043 [P] [US4] Test (sync and async): a closed local port raises `ConnectError`. File: `tests/integration/test_error_connect.py`. Accept: Fails before the mapping task, passes after.
- [X] T044 [P] [US4] Test (sync and async): silent server with `timeout=0.5` raises `TimeoutError` between 0.4 s and 2 s, and the error is also an instance of builtin `TimeoutError`. File: `tests/integration/test_error_timeout.py`. Accept: Fails before the mapping task, passes after.
- [X] T045 [P] [US4] Test (sync and async): a malformed URL and `ftp://x` raise `InvalidRequestError` and the server records zero connections. File: `tests/integration/test_error_invalid_url.py`. Accept: Fails before the pre-validation task, passes after.
- [X] T046 [P] [US4] Test (sync and async): a body cut off mid-stream raises `TransportError`, never returns a short body. File: `tests/integration/test_error_truncated.py`. Accept: Fails before the mapping task, passes after.
- [X] T047 [P] [US4] Test: every exception is a `HyperlyError`; `DnsError`, `ConnectError`, `TimeoutError` are `TransportError`; `InvalidRequestError` and `BodyTooLargeError` are not; one client is reusable after each failure. File: `tests/unit/test_error_hierarchy.py`. Accept: Fails before the exception-classes task, passes after.
- [X] T048 [P] [US4] Test: non-finite or non-positive `timeout` and negative `max_body_size` raise `InvalidRequestError` with zero connections (data-model.md Request parameters.timeout, Request parameters.max_body_size). File: `tests/unit/test_validation.py`. Accept: Fails before the validation task, passes after.
- [X] T049 [P] [US4] Test: error messages contain the category and host and never userinfo, path, query or header values (data-model.md Library errors.message). File: `tests/unit/test_error_messages.py`. Accept: Fails before the sanitising task, passes after.
- [X] T050 [P] [US4] Test: `Client.get` and `AsyncClient.get` default to `timeout=30.0` and `max_body_size=67108864` (inspect the signatures) (FR-013, data-model.md Request parameters.timeout, Request parameters.max_body_size). File: `tests/unit/test_defaults.py`. Accept: Fails before the validation task, passes after.
- [X] T051 [US4] Add the remaining exception classes: `InvalidRequestError`, `BodyTooLargeError`, `DnsError`, `ConnectError`, `TimeoutError` (also derives builtin `TimeoutError`), with `category`, `host`, `message` (data-model.md Library errors.category, Library errors.host, Library errors.message). File: `src/error.rs`. Accept: T047 passes.
- [X] T052 [US4] Implement `map_reqwest_error` in the order `is_timeout`, `is_dns`, `is_connect`, otherwise `TransportError` (research D-10). File: `src/error.rs`. Accept: `cargo test map_` passes; T042, T043, T044, T046 pass.
- [X] T053 [US4] Implement message sanitising that keeps category and host and drops userinfo, path and query. File: `src/error.rs`. Accept: `cargo test sanitise_` passes; T049 passes.
- [X] T054 [US4] Pre-validate the URL (absolute, scheme `http` or `https`, host present) before any I/O and raise `InvalidRequestError` (data-model.md Request parameters.url). File: `src/fetch.rs`. Accept: T045 passes.
- [X] T055 [US4] Add one `_validated_args(timeout, max_body_size)` helper and call it from both `Client.get` and `AsyncClient.get` (data-model.md Request parameters.timeout, Request parameters.max_body_size). File: `python/hyperly/_client.py`. Accept: T048 passes.
- [X] T056 [US4] Add the new exception classes to the stubs. File: `python/hyperly/_native.pyi`. Accept: `mypy --strict python/hyperly/_native.pyi` exits 0.
- [X] T057 [US4] Export `InvalidRequestError`, `BodyTooLargeError`, `DnsError`, `ConnectError`, `TimeoutError` in `__all__`. File: `python/hyperly/__init__.py`. Accept: T042, T043, T044, T045, T046, T047, T048, T049, T050 all pass.

**Checkpoint**: all failure modes surface as catchable exceptions, sync and async.


---

## Phase 8: User Story 5 - Bounded responses and verified HTTPS (P2)

**Goal**: responses are size-capped and HTTPS is only accepted for trusted certificates.

**Independent Test**: serve an oversized body and a self-signed HTTPS endpoint locally; confirm refusal, and confirm a trusted HTTPS endpoint succeeds.

- [X] T058 [US5] Extend the server with a generated large body of configurable size and an option to declare a larger `Content-Length` than it sends. File: `tests/support/server.py`. Accept: Raw-socket probe receives a body of the requested size, and the declared-length option produces a header larger than the bytes sent.
- [X] T059 [P] [US5] Test (sync and async): a body over `max_body_size` raises `BodyTooLargeError` after the server sent at most limit plus one chunk; a body exactly at the limit succeeds; an oversized `Content-Length` is rejected before any body byte is read; the default limit is 64 MiB. File: `tests/integration/test_body_limit.py`. Accept: Fails before the bounded-read task, passes after.
- [X] T060 [P] [US5] Test (sync and async): an HTTPS server with a self-signed certificate (generated with `trustme`) is rejected with `TransportError` and no response (FR-014). File: `tests/integration/test_tls_rejects_self_signed.py`. Accept: Fails before the mapping task, passes after.
- [X] T061 [P] [US5] Test: an HTTPS GET to an endpoint the system trusts returns the response, using the approach recorded by the Spike B task (FR-014, spec Story 5 scenario 5). File: `tests/integration/test_https_trusted.py`. Accept: Passes in CI using the recorded approach; skipped with a reason when that approach is unavailable.
- [X] T062 [US5] Spike B (research D-6, R-1): decide how a positive-HTTPS test will run (CI-installed test CA versus an opt-in public-host smoke test) and record the decision and the exact command. File: `specs/001-walking-skeleton/research.md`. Accept: The file has a "Spike B result" section naming the approach and the command, and the command was run once successfully.
- [X] T063 [US5] Add `rustls 0.23` as a direct dependency (feature `aws-lc-rs`) so the crypto provider can be inspected in a test. File: `Cargo.toml`. Accept: `cargo check` exits 0 with the dependency resolved to the same version reqwest uses (`cargo tree -d` shows no duplicate rustls).
- [X] T064 [US5] Test `pq_hybrid_enabled`: the default aws-lc crypto provider offers the `X25519MLKEM768` key-exchange group (constitution I; addenda A-6). If it does not, record the finding in `research.md` as a constitution deviation instead of weakening the test. File: `src/fetch.rs`. Accept: `cargo test pq_hybrid_enabled` passes, or the deviation is recorded and the user informed.
- [X] T065 [US5] Replace the whole-body read with the bounded read: early `Content-Length` check, then running total over `chunk()`, abort with `BodyTooLargeError` at the limit (data-model.md Request parameters.max_body_size). File: `src/fetch.rs`. Accept: T059 passes.

**Checkpoint**: body bound and TLS verification hold, sync and async.


---

## Phase 9: User Story 6 - Async path never blocks the event loop (P2)

**Goal**: other tasks on the loop keep running on time during an async request.

**Independent Test**: heartbeat task plus a slow request; assert the maximum gap.

- [X] T066 [P] [US6] Test: with a 1 s delayed response, a 10 ms heartbeat task has no gap above 50 ms (SC-004). File: `tests/integration/test_event_loop.py`. Accept: Passes 20 consecutive runs on every CI platform; threshold read from `HEARTBEAT_MAX_GAP_MS` (default 50); if it fails, the fix task below applies.
- [X] T067 [P] [US6] Test: receiving a 32 MiB body alongside the 10 ms heartbeat keeps the maximum gap under 50 ms (spec Story 6 scenario 2). File: `tests/integration/test_event_loop_large_body.py`. Accept: Passes 20 consecutive runs on every CI platform (same threshold variable); if it fails, the fix task below applies.
- [X] T068 [P] [US6] Test: cancelling the awaiting task during connect and during awaiting-headers returns control within 100 ms and leaves the loop able to run new tasks (spec Story 6 scenario 3). File: `tests/integration/test_task_cancel.py`. Accept: Passes; if it fails, the fix task below applies.
- [X] T069 [P] [US6] Test: while a sync `Client.get` waits on a 1 s delayed response, a background Python thread keeps incrementing a counter (the interpreter lock is released during the wait) (FR-010). File: `tests/integration/test_sync_releases_gil.py`. Accept: Counter advances at least 50 times during the wait.
- [X] T070 [P] [US6] Test: a sync `Client.get` called inside a running event loop returns the correct response and blocks that loop only for its duration (documented behaviour, spec edge case). File: `tests/integration/test_sync_in_running_loop.py`. Accept: Passes; the heartbeat gap during the call is roughly the request time.
- [X] T071 [US6] Run the heartbeat, large-body and cancel tests above; if any fails, fix the blocking cause in `src/engine.rs` or `src/fetch.rs` and note the cause in `docs/walking-skeleton.md`; if all pass first time, add one line to `research.md` saying no change was needed. File: `src/engine.rs`. Accept: T066, T067, T068, T069, T070 all pass.

**Checkpoint**: event loop stays responsive.


---

## Phase 10: User Story 7 - Repeatable build and test pipeline (P2)

**Goal**: one command builds wheels, installs them clean and runs everything against the installed wheel, per platform.

**Independent Test**: run it twice on an unchanged commit and compare; inject a failure and confirm it fails.

**Note**: the wheel-layout and native-build spikes live in the separate risk-spike track (Phase 3); T-numbers for the CI tasks that depend on them are called out in each task.

- [X] T072 [P] [US7] Pin the Rust toolchain: stable channel with `rustfmt` and `clippy` components. File: `rust-toolchain.toml`. Accept: `rustup show active-toolchain` reports stable and `cargo fmt --version` and `cargo clippy --version` run.
- [X] T073 [P] [US7] Add the advisory and license policy for `cargo deny`. File: `deny.toml`. Accept: `cargo deny check advisories licenses` exits 0.
- [X] T074 [US7] Create the pipeline runner: ordered step list, per-step pass/fail summary, non-zero exit on the first failure, and `PIPELINE_INJECT_FAILURE=<step>` support (standard library only). File: `scripts/pipeline.py`. Accept: `PIPELINE_INJECT_FAILURE=lint python scripts/pipeline.py` exits non-zero and prints the failing step name `lint`.
- [X] T075 [US7] Add the lint steps to the runner: `cargo fmt --check`, `cargo clippy -- -D warnings`, `cargo deny check`, `ruff check`, `mypy`. File: `scripts/pipeline.py`. Accept: On a clean tree the lint steps all report pass.
- [X] T076 [US7] Add the build steps: `cargo test`, `maturin build --release`, then the install-check script on the produced wheel for `tests/packaging`. File: `scripts/pipeline.py`. Accept: A wheel appears in `target/wheels/` and the packaging tests pass from a fresh venv.
- [X] T077 [US7] Add the test step: run `tests/unit` and `tests/integration` against the installed wheel in the same fresh venv. File: `scripts/pipeline.py`. Accept: Output shows `hyperly.__file__` under the venv's `site-packages` and pytest passes.
- [X] T078 [P] [US7] Test: with `PIPELINE_INJECT_FAILURE=lint` the pipeline exits non-zero and names the step (spec Story 7 scenario 3). File: `tests/packaging/test_pipeline_fails_on_breakage.py`. Accept: Passes.
- [X] T079 [US7] Create the CI workflow with the Linux glibc jobs (x86_64 and aarch64), each running `python scripts/pipeline.py` with Rust build caching. File: `.github/workflows/ci.yml`. Accept: Both jobs green on a pushed branch.
- [X] T080 [US7] Add the Linux musl jobs (x86_64 and aarch64) in Alpine containers with `ca-certificates` installed. File: `.github/workflows/ci.yml`. Accept: Both jobs green.
- [X] T081 [US7] Add the macOS jobs (x86_64 and arm64); confirm current runner labels first (research D-14). File: `.github/workflows/ci.yml`. Accept: Both jobs green.
- [X] T082 [US7] Add the Windows jobs: x86_64 with `AWS_LC_SYS_PREBUILT_NASM=1`, arm64 with the clang-cl component. File: `.github/workflows/ci.yml`. Accept: Both jobs green.
- [X] T083 [US7] Add the Python dimension: 3.13, 3.14, 3.14t, 3.15, 3.15t, using the wheel plan recorded by the Spike A task. File: `.github/workflows/ci.yml`. Accept: Every platform runs every applicable interpreter and is green.
- [X] T084 [US7] Add a job that uploads each built wheel as an artifact and a second job on a separate clean runner per platform that installs it and runs `tests/packaging` (FR-001, FR-016). File: `.github/workflows/ci.yml`. Accept: The clean-runner install job is green for every platform, and the job log shows wheel download to first successful GET took under 2 minutes (SC-001).
- [X] T085 [US7] Add a scheduled workflow that runs the pipeline 10 times on an unchanged commit and fails if outcomes differ or any run exceeds 15 minutes per platform (SC-006). File: `.github/workflows/repeat.yml`. Accept: One scheduled or manual run completes with 10 identical green outcomes.
- [X] T086 [US7] Write the pipeline guide: how to run it locally per platform, prerequisites (NASM or `AWS_LC_SYS_PREBUILT_NASM=1` on Windows x86_64, clang-cl on Windows arm64, `ca-certificates` on minimal Linux) and troubleshooting. File: `docs/pipeline.md`. Accept: Every command in the guide was run once and worked.
- [ ] T087 [US7] **Deferred (2026-12-10, project owner): not required to close 001; SC-007 is unverified.** Have someone unfamiliar with the project follow the guide on their own platform; record the minutes taken and any gaps in the guide (SC-007). File: `docs/pipeline.md`. Accept: Recorded time is under 30 minutes, or the gaps found are fixed and the walkthrough repeated.
- [X] T088 [US7] Delete the throwaway spike workflow now that the CI workflow covers those targets. File: `.github/workflows/spike-awslc.yml`. Accept: The file is gone and the CI workflow is still green.

**Checkpoint**: pipeline green on all target platforms; injected-failure test passes.


---

## Phase 11: User Story 8 - Clean resource release (P3)

**Goal**: no leaked connections, tasks or threads; the process exits normally.

**Independent Test**: 1,000 mixed requests, then compare resource counts with the baseline.

- [X] T089 [US8] Add a fixture that counts client-side connections (sockets whose remote port is the test server's port, via `psutil`), live threads and pending asyncio tasks, so the in-process test server's own sockets never pollute the baseline. File: `tests/conftest.py`. Accept: A one-line test shows the counts are stable across two consecutive snapshots at idle.
- [X] T090 [P] [US8] Test: after 1,000 mixed successful and failed requests (sync and async), plus cancelled awaits and abandoned (never closed) clients, the three counts equal the baseline (SC-005, spec Story 8 scenarios 1-2). File: `tests/integration/test_cleanup.py`. Accept: Fails before the close task, passes after.
- [X] T091 [P] [US8] Test: a subprocess script that makes one request and ends exits within 2 s (spec Story 8 scenario 3). File: `tests/integration/test_exit.py`. Accept: Passes.
- [X] T092 [P] [US8] Test: 16 threads share one `Client` and each gets the response for its own path. File: `tests/integration/test_threads.py`. Accept: Passes.
- [X] T093 [P] [US8] Test: `close()` is idempotent and `get` on a closed client raises `HyperlyError` (data-model.md Client / AsyncClient). File: `tests/integration/test_client_lifecycle.py`. Accept: Fails before the close task, passes after.
- [X] T094 [P] [US8] Test: a forked child using an inherited client raises `HyperlyError`; skipped on Windows. File: `tests/integration/test_fork_guard.py`. Accept: Fails before the fork-guard task, passes after (on Linux and macOS).
- [X] T095 [US8] Implement `Engine.close()` so the `reqwest::Client` and its pooled connections are dropped, and make later calls raise `HyperlyError`. File: `src/engine.rs`. Accept: T093 engine-level assertions pass.
- [X] T096 [US8] Add `close`, `__enter__`, `__exit__` to `Client` and `aclose`, `__aenter__`, `__aexit__` to `AsyncClient`, all calling `Engine.close()`. File: `python/hyperly/_client.py`. Accept: T090, T093 pass.
- [X] T097 [US8] Add the PID guard to the runtime accessor so use after `fork` raises `HyperlyError` (research D-9). File: `src/runtime.rs`. Accept: T094 passes.
- [X] T098 [US8] Run T090, T091, T092; fix any leak or hang they expose (runtime threads, pool, abandoned tasks) in `src/runtime.rs` or `src/engine.rs`. File: `src/engine.rs`. Accept: All three pass on Linux, macOS and Windows runners.

**Checkpoint**: resources are released and the process exits promptly.


---

## Phase 12: Polish and cross-cutting

- [X] T099 [P] Write the behaviour document: defaults (30 s timeout, 64 MiB limit, pool 16 idle per host and 30 s idle, 100-header cap, Tokio worker-thread count), trust-root policy and the minimal-image CA caveat, sync-call-inside-event-loop behaviour, fork behaviour, redirects never followed, `TransportError` as catch-all, free-threaded scope (3.14t, 3.15t), "not for untrusted URLs (SSRF policy deferred)", and the naming note (unrelated to the `hyper` crate and the old Python `hyper` package) (FR-020, constitution X). File: `docs/walking-skeleton.md`. Accept: Every default stated in the document matches `contracts/python-api.md` and `data-model.md`.
- [X] T100 [P] Create the parity matrix with rows for GET, response object, headers, exceptions and the body-size bound, including the deliberate Dio difference that a non-2xx status returns a response instead of raising (FR-020, constitution VIII). File: `docs/parity-matrix.md`. Accept: Each row has Hyperly equivalent, API status, engine status, test status and known differences filled in.
- [X] T101 [P] Test: receiving a body just under the limit keeps peak process memory under 3 times the body size (constitution VII memory check). File: `tests/integration/test_memory_bound.py`. Accept: Passes on Linux.
- [X] T102 [P] Test: `sorted(hyperly.__all__)` equals the exact name list in `contracts/python-api.md`. File: `tests/packaging/test_public_names_match_contract.py`. Accept: Passes.
- [X] T103 Run every scenario in the quickstart against a freshly built wheel and correct any command that does not work. File: `specs/001-walking-skeleton/quickstart.md`. Accept: Each quickstart command was run and produced its stated expected result.
- [X] T104 Re-run the Constitution Check against the finished code and append the result, including accepted deferrals, to the end of the plan. File: `specs/001-walking-skeleton/plan.md`. Accept: Each of Principles I-X has a final status line with evidence.
- [X] T105 Update the open-items list with the final outcomes of Spike A, Spike B, Spike C, the macOS aws-lc check and the runner labels. File: `specs/001-walking-skeleton/research.md`. Accept: The list has no item without an outcome.

---

## Dependencies and order

- Setup → Foundational → stories. Only the native-module scaffold blocks every story.
- The risk spikes (Phase 3) run in parallel from the start; only the CI tasks in User Story 7 wait for their results.
- US1 starts right after Foundational. US2 needs only Foundational. US3 needs the shared `fetch` and `Engine` from US2. US4 edits US2's core files, so it follows US3. US5 follows US4 (it reuses the exception classes and the test server). US6 needs US3 and the server behaviours from US4 and US5. US7's runner needs the install-check script from US1 and runs every earlier story's tests. US8 edits the same engine files as US4, so it follows US5.
- In a story: tests first (confirm they fail), then Rust core, then Python layer, then stubs and exports.
- Same-file edits are never parallel: `src/fetch.rs`, `src/engine.rs`, `src/error.rs`, `python/hyperly/_client.py`, `python/hyperly/_native.pyi`, `python/hyperly/__init__.py`, `tests/support/server.py`, `tests/conftest.py`, `scripts/pipeline.py`, `.github/workflows/ci.yml`, `Cargo.toml` and `research.md` are each edited by several tasks in sequence.

## Parallel examples

- US1 tests: T009, T010, T011, T012 together.
- US2 tests: T019, T020, T021, T022, T023 together once T018 is done.
- US4 tests: T042 to T050 together.
- US7: T072 and T073 together.
- Polish: T099, T100, T101, T102 together.

## Implementation strategy

1. **MVP = US1 + US2 + US3.** Stop there and demo the Python → Rust → network → Python path.
2. Add US4 to US7 as the P2 increment. Start the two risk spikes (T007, T008) at the very beginning: if either fails, research D-3 or D-7 must be revisited before more is built.
3. Finish with US8 and Polish.
4. Sizing: US2 (18 tasks), US4 (17) and US7 (17, mostly small CI-config edits) are the largest stories; if a story slips past two days, split it at its checkpoint boundary rather than adding scope.

## Summary

Total tasks: 105.

---

## Phase 13: Convergence

- [X] T106 [US4] Stop a huge finite `timeout` (for example `1e300`) from panicking in `Duration::from_secs_f64`; reject it as `InvalidRequestError` in `_validated_args` (cap at a documented maximum) and use `Duration::try_from_secs_f64` in `fetch` as a backstop, per FR-008, US4/AC5, data-model.md Request parameters.timeout (contradicts; CRITICAL for the "process stays healthy" guarantee, HIGH). File: `python/hyperly/_client.py`, `src/fetch.rs`. Accept: `Client().get(url, timeout=1e300)` raises `InvalidRequestError`, never `PanicException`; a new case in `tests/unit/test_validation.py` fails before and passes after.
- [X] T107 [US4] Raise `InvalidRequestError` for a `max_body_size` above the engine's `u64` range (for example `2**64`) instead of leaking `OverflowError`, per data-model.md Request parameters.max_body_size (partial). File: `python/hyperly/_client.py`. Accept: new case in `tests/unit/test_validation.py` fails before and passes after; zero connections made.
- [X] T108 [US4] Make every `InvalidRequestError` raised from Python validation carry `category`, `host` and `message` like the Rust-raised ones, per data-model.md Library errors.category, Library errors.host, Library errors.message and FR-009 (partial). File: `python/hyperly/_client.py`. Accept: `tests/unit/test_error_messages.py` gains a case asserting those three attributes on a validation error; fails before, passes after.
- [X] T109 [US1] Make the exception classes report a public `__module__` (`hyperly`) instead of `hyperly._native`, then drop the exemption list from the public-surface test, per FR-002 and T010 (contradicts, MEDIUM). File: `src/error.rs`. Accept: `hyperly.HyperlyError.__module__ == "hyperly"` and `tests/packaging/test_public_surface.py` passes with no exempted names.
- [X] T110 [US5] Tighten the "stops reading soon after the limit" assertion to a realistic bound (observed: 1.2 MiB sent for a 100 KB limit on a 500 MB body; assert under limit plus 16 MiB), per spec US5/AC1 and T059 (partial, LOW). File: `tests/integration/test_body_limit.py`. Accept: the test passes and fails if the engine buffers the whole body (check by temporarily removing the running-total check).

---

## Phase 14: Convergence

- [X] T111 [US4] Make `get` raise `InvalidRequestError` for a non-`str` `url` (for example `None` or `bytes`) instead of leaking `TypeError`, per data-model.md Request parameters.url and the "bad argument" case in Library errors (partial). File: `python/hyperly/_client.py`. Accept: `Client().get(None)` and `await AsyncClient().get(b"http://x/")` raise `InvalidRequestError` with zero connections; new cases in `tests/unit/test_validation.py` fail before and pass after.
- [X] T112 [US4] Make `_validated_args` reject an `int` `timeout` too large for a float (for example `10**400`, which raises `OverflowError` in `math.isfinite`) as `InvalidRequestError`, per data-model.md Request parameters.timeout and FR-008 (partial; same family as T106). File: `python/hyperly/_client.py`. Accept: `Client().get(url, timeout=10**400)` raises `InvalidRequestError`; new case in `tests/unit/test_validation.py` fails before and passes after.
- [X] T113 [US5] Add a test that a response with more than 100 headers is refused with `TransportError` rather than accepted or crashing, so the documented header cap in `docs/walking-skeleton.md` is backed by evidence, per plan: Constitution III and FR-011 (partial; behaviour observed with 150 and 2000 headers, untested). File: `tests/integration/test_header_cap.py`. Accept: the test passes sync and async; 100 headers succeed and 150 raise `TransportError`.
