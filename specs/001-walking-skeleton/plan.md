# Implementation Plan: Walking Skeleton

**Branch**: `001-walking-skeleton` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-walking-skeleton/spec.md`

## Summary

Prove the Python → Rust engine → network → Python path with the smallest slice: `Client.get()` and `AsyncClient.get()` returning status, headers and raw body, with failures as a small Python exception hierarchy, a 64 MiB body bound, no redirect following, and a single-entry-point pipeline that builds wheels, installs them clean and tests the installed wheel on every target platform. Approach (details and evidence in [research.md](research.md)): PyO3 0.30 bindings, `pyo3-async-runtimes` (Tokio) for the asyncio bridge, `reqwest` 0.13 (rustls, aws-lc, platform verifier) as the engine, maturin packaging; thin pure-Python public layer over a private `hyperly._native` module.

## Technical Context

**Language/Version**: Rust 1.85+ (MSRV from pyo3 0.30 and reqwest 0.13.5); Python 3.13+ (3.13, 3.14, 3.15 GIL builds; 3.14t, 3.15t free-threaded; 3.13t excluded, see research D-2)

**Primary Dependencies**: pyo3 0.30.1, pyo3-async-runtimes 0.30.0 (tokio), tokio 1.54, reqwest 0.13.5 (`default-features = false`, features `rustls`, `http2`), maturin 1.16.0. Zero required Python runtime dependencies.

**Storage**: N/A

**Testing**: pytest + pytest-asyncio against the installed wheel; stdlib local test server; `trustme` (dev only) for the rejected-self-signed-certificate test; `cargo test` for Rust unit tests

**Target Platform**: Linux x86_64 and aarch64 (glibc, musl), macOS x86_64 and arm64, Windows x86_64 and arm64; ABI variants per research D-3

**Project Type**: library (mixed Rust/Python package built by maturin)

**Performance Goals**: no throughput claims in this feature. Correctness-oriented targets only: event-loop gap ≤ 50 ms during a 1 s request (SC-004); pipeline ≤ 15 min per platform (SC-006)

**Constraints**: body bounded at 64 MiB default; per-request timeout default 30 s; pool bounded at 16 idle connections per host, 30 s idle; GIL released while waiting on the network (sync path); no Rust types in the public API; no proxy, redirect, cookie or decompression behaviour

**Scale/Scope**: about 300 lines of Rust, 250 lines of Python, around 45 test files, 2 workflow files, 1 pipeline script

## Constitution Check

*GATE: passes before Phase 0; re-checked after Phase 1 design: unchanged.*

| Principle | Status | Notes |
|-----------|--------|-------|
| I Secure by default | **Pass with one justified deferral** | Certificate verification on with no way to disable it; platform verifier is the only trust policy (D-6); no credentials logged (no logging at all); redirects never followed, so nothing is forwarded cross-origin. Post-quantum hybrid key exchange is left at the rustls default; a unit test (in the TLS story) asserts the provider offers X25519MLKEM768, and a failure is recorded as a constitution deviation. SSRF policy: not in this feature (see Complexity Tracking). |
| II Genuine cancellation | **Partial, justified** | Cancel tokens are out of scope. Cancelling the awaiting asyncio task drops the Rust future (D-8) and is tested for connect and awaiting-headers phases only; per-phase coverage deferred to the cancellation feature. |
| III Bounded resources | **Pass** | Body ≤ 64 MiB (early reject on `Content-Length`, running total otherwise); pool 16 idle/host, 30 s idle; header count 100 (reqwest default, documented); no unbounded queue exists. |
| IV Predictable configuration | **Pass (trivially)** | No configuration layers; only per-call arguments. Sync and async share one Rust core function, so limits and error mapping cannot diverge. |
| V Clean public API | **Partial, justified** | Public surface is Python-only; `_native` private; type hints and `py.typed`; the exception hierarchy is the minimal subset (spec FR-008); the TLS, cancellation, redirect, status and serialization classes required by Principle V follow with their features (see Complexity Tracking). |
| VI No copied reference defects | **Pass** | A-10 (queued interceptors) not applicable. A-11 empty-body: empty body returns `b""`; regression tests `test_empty_body_204`, `test_empty_body_zero_length_200`. Deliberate Dio difference recorded: a non-2xx status returns a response rather than raising (FR-007). |
| VII Test discipline | **Pass** | Normal, failure, concurrency (threads and tasks), resource-cleanup (SC-005), and event-loop-latency checks are in the plan; a large-body memory-bound test covers the memory check. |
| VIII Parity tracking | **Pass** | Task: create `docs/parity-matrix.md` with the GET, response and error rows (FR-020). |
| IX Quality gates | **Pass** | ruff, mypy, rustfmt, clippy, `cargo deny` run in the pipeline; no performance claims, so no benchmarks required. |
| X Documented behaviour | **Pass** | `docs/walking-skeleton.md` documents defaults, limits, trust-root policy, sync-in-loop behaviour, fork behaviour and failure modes. |

## Project Structure

### Documentation (this feature)

```text
specs/001-walking-skeleton/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── python-api.md
├── checklists/
│   └── requirements.md
└── tasks.md              # created by /speckit-tasks
```

### Source Code (repository root)

```text
Cargo.toml                    # crate hyperly-engine, publish = false, cdylib, MSRV 1.85
pyproject.toml                # maturin backend; requires-python >=3.13; module-name hyperly._native
deny.toml                     # cargo-deny advisory policy
src/
├── lib.rs                    # pymodule, exception registration
├── runtime.rs                # process-wide Tokio runtime, fork (PID) guard
├── engine.rs                 # Engine pyclass: get_blocking, get_async, close
├── fetch.rs                  # shared core: build request, bounded body read
└── error.rs                  # reqwest error -> exception category mapping, message sanitising
python/hyperly/
├── __init__.py               # public names, __version__, __all__
├── _native.pyi               # stubs for the private module
├── _client.py                # Client, AsyncClient
├── _models.py                # Response, Headers
└── py.typed
tests/
├── conftest.py               # local test endpoint fixtures
├── support/server.py         # stdlib scripted HTTP server
├── unit/                     # Headers, argument validation
├── integration/              # sync, async, errors, body limit, redirects, event loop, cleanup, threads, contextvars
└── packaging/                # import from installed wheel, refuse old Python, free-threaded GIL check
rust-toolchain.toml           # pinned toolchain
scripts/pipeline.py           # single local/CI entry point
scripts/install_check.py      # install a wheel in a fresh venv and run tests there
.github/workflows/ci.yml      # matrix: platform x python x musl/glibc, calls scripts/pipeline.py
.github/workflows/repeat.yml  # scheduled 10x reproducibility run
docs/
├── pipeline.md               # how to run the pipeline locally
├── walking-skeleton.md       # behaviours, defaults, limits, trust-root policy
└── parity-matrix.md          # created by this feature
```

**Structure Decision**: single mixed Rust/Python project (maturin "mixed layout": Rust in `src/`, Python in `python/`). One crate, no workspace, because there is nothing to split yet; revisit when a second crate (for example the cookie jar or transport abstraction) appears.

## Foundational work and risk spikes

Only one item blocks every story: a crate and package scaffold that builds an importable `hyperly._native`. The scripted test endpoint, fixtures and install-check script arrive with the first story that needs them. Two risk spikes run as a parallel track (not stories): (a) maturin emits the abi3, `cp314t` and `abi3t`/`cp315t` wheels from one crate (research D-3); (c) aws-lc compiles on macOS and both Windows targets (D-7). The positive-HTTPS spike (b, D-6/R-1) sits in the bounded-responses-and-TLS story.

## Complexity Tracking

The deferrals below (SSRF policy, partial cancellation, narrower error hierarchy, narrower free-threaded scope) are accepted for this feature only.

| Deviation | Why needed | Simpler alternative rejected because |
|-----------|------------|--------------------------------------|
| SSRF policy (constitution I) not built here | The skeleton accepts any URL by design and has no client configuration surface in which to enable a policy | A policy toggle needs the configuration layer, which is out of scope. It is scheduled as its own feature; until then the README states the skeleton is not for untrusted URLs |
| Genuine cancellation only partly delivered (II) | Cancel tokens are explicitly out of scope | Implementing tokens here would break the "walking skeleton" size limit |
| Error hierarchy narrower than Principle V (no TLS, cancellation, redirect, status, serialization classes) | The skeleton has no feature that can raise them; FR-008 lists the five categories it can produce | Defining unused classes now would be untested public API that later features may need to reshape |
| Free-threaded scope narrowed to 3.14t/3.15t | PyO3 ≥ 0.29 no longer supports 3.13t (research D-2) | Pinning PyO3 0.28 would keep 3.13t but forgo `abi3t` and leave the stack two minors behind |

## Final Constitution Check (after implementation, 2026-12-10)

Evidence is from Linux x86_64 only; macOS and Windows have not been run.

| Principle | Final status | Evidence |
|-----------|--------------|----------|
| I Secure by default | Pass with the SSRF deferral | `test_tls_rejects_self_signed.py` (rejected), `test_https_trusted.py` (trusted CA accepted), `cargo test pq_hybrid_enabled` (X25519MLKEM768 offered, one rustls version), redirects never followed (`test_redirect_not_followed.py`). SSRF policy still deferred. |
| II Genuine cancellation | Partial, as planned | `test_task_cancel.py` covers connect and awaiting-headers only; cancel tokens deferred. |
| III Bounded resources | Pass | `test_body_limit.py`, `test_memory_bound.py`, pool settings in `src/fetch.rs`. The 100-header cap is the hyper default and is not tested. |
| IV Predictable configuration | Pass | One Rust `fetch` core serves both paths; `tests/unit/test_validation.py`, `test_defaults.py`. |
| V Clean public API | Partial, as planned | `hyperly._native` private (`test_public_surface.py`), `py.typed` shipped, names match the contract (`test_public_names_match_contract.py`). Exception classes live in `hyperly._native` and are re-exported, so their `__module__` is `hyperly._native`. |
| VI No copied reference defects | Pass | `test_empty_body.py` (204, 205, 304, zero-length 200); non-2xx returned, not raised (`test_sync_non2xx.py`). |
| VII Test discipline | Pass | normal, failure, concurrency (`test_async_concurrent.py`, `test_threads.py`), cleanup (`test_cleanup.py`), event-loop latency, memory; `cargo test` for error mapping, sanitising, runtime, TLS provider. |
| VIII Parity tracking | Pass | `docs/parity-matrix.md`. |
| IX Quality gates | Pass locally | `python scripts/pipeline.py` green on Linux (rustfmt, clippy, cargo deny, ruff, mypy). Not yet green in CI. |
| X Documented behaviour | Pass | `docs/walking-skeleton.md`, `docs/pipeline.md`. |
