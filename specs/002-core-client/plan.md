# Implementation Plan: Core Client Behaviours

**Branch**: `002-core-client` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-core-client/spec.md`

## Summary

Turn the GET-only client from 001 into a full request and response client. Python builds the request (URL, merging, encoding) and interprets the response. The Rust engine sends it, and now owns redirects, the four time limits, the request cap and streaming reads, because reqwest's own redirect and timeout handling cannot meet the spec ([research.md](research.md) sections 2 and 3).

## Technical Context

**Language/Version**: Rust (MSRV 1.85), Python 3.13+ including free-threaded 3.14t and 3.15t

**Primary Dependencies**: as 001 (pyo3 0.30.1, pyo3-async-runtimes 0.30.0, reqwest 0.13.5, tokio 1.54, maturin). Added: reqwest features `gzip`, `brotli`, `zstd`, `deflate`; tokio features `time`, `sync`; direct use of `hyper`, `http-body`, `bytes`, `tower-layer`, `tower-service`, all already in the dependency tree. No Python runtime dependency.

**Storage**: N/A

**Testing**: `cargo test`, pytest and pytest-asyncio against local scripted servers, `scripts/pipeline.py`

**Target Platform**: the 001 matrix (Linux glibc and musl, macOS, Windows; x86_64 and arm64)

**Project Type**: library

**Performance Goals**: SC-005 (1 GiB stream adds under 32 MiB), SC-006 (limits fire within 500 ms). No speed claims.

**Constraints**: bounded memory; the event loop is never blocked; identical sync and async behaviour; 001 calls keep working

**Scale/Scope**: 8 user stories of one to two days; default cap of 100 requests in progress per client

## Constitution Check

| Principle | Verdict | Note |
|---|---|---|
| I Secure by default | **Pass with one justified deviation** | See Complexity Tracking. Credentials stripped cross-origin, downgrade refused, no Referer, client credentials scoped to the base URL |
| II Genuine cancellation | Pass | Cancel tokens are 003. Task cancellation drops the future and releases the slot; tested |
| III Bounded resources | **Pass with one justified deviation** | Request cap, body limit on decoded bytes, 64 KiB request pieces, pull-based streaming, 100-header cap |
| IV Predictable configuration | Pass | One merge function used by every entry point; one send path |
| V Clean public API | Pass | Only primitives cross into Python; errors form one tree |
| VI Correct by design | Pass | A-11 empty-body cases get named regression tests |
| VII Test discipline | Pass | Normal, failure, concurrency, cleanup and memory tests per story |
| VIII Parity tracking | Pass | `docs/parity-matrix.md` updated in each story |
| IX Quality gates | Pass | Existing pipeline; no benchmark claims |
| X Documented behaviour | Pass | `docs/client.md` with the merge, serialization, empty-body, redirect and timeout tables |

Re-checked after design: unchanged.

## Project Structure

### Documentation (this feature)

```text
specs/002-core-client/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/python-api.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
src/
├── lib.rs
├── runtime.rs           # unchanged
├── engine.rs            # Engine and ResponseHandle classes, request cap
├── exchange.rs          # one hop with its time limits (grows out of fetch.rs)
├── redirect.rs          # hop rules, header stripping, history
├── body.rs              # request body that reports send progress
├── connect.rs           # connector hook for the connect limit
└── error.rs             # new classes, TLS classification

python/hyperly/
├── __init__.py
├── _client.py           # Client, AsyncClient
├── _config.py           # settings, "not given" marker, merge rules
├── _build.py            # URL, query, headers, body encoding
├── _models.py           # Headers, Request, Response, Redirect
├── _native.pyi
└── py.typed

tests/{unit,integration,packaging,support}/   # as 001
docs/client.md                                 # behaviour reference
```

**Structure Decision**: the single-package layout of 001. `fetch.rs` is replaced by `exchange.rs` and `redirect.rs`; the private engine methods change, the public 001 API does not break.

## Delivery order

1. Foundation: send path with a response handle, test server with keep-alive and request capture.
2. Stories 1, 2, 3, 4 (P1), in that order.
3. Spike S1, then stories 5, 6, 7 (P2). Compression arrives with story 3 after spikes S2 and S3.
4. Story 8 (P3).

## Owner decisions (2026-12-10)

- The send limit measures data handed to the connection; FR-024 and story 5 say so (research D-1).
- No compression-ratio limit, only the size limit (FR-017, a deliberate difference from addendum A-16).

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle I: a 307 or 308 resends the body to another origin, and a body can hold credentials | Owner's clarification on 2026-12-10, for parity with browsers and Dio | Refusing the hop was recommended and declined. Headers are still stripped, and the docs advise turning redirects off for credential bodies |
| Principle III: the queue of requests waiting for a slot has no limit | Owner's decision on 2026-12-10. Each waiter is a call the application made, and default limits bound how long it waits | A `max_waiting` setting adds an option and an error class for load the application already controls |
| Two reqwest clients per Hyperly client | tower-http decodes whatever `Content-Encoding` says | One client cannot return a body "as sent" or keep HEAD headers (research D-3). Cost: two pools, so the idle maximum applies to each |
