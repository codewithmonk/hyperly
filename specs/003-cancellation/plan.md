# Implementation Plan: Cancellation

**Branch**: `003-cancellation` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-cancellation/spec.md`

## Summary

A `CancelToken` backed by tokio-util's `CancellationToken`. The engine races every wait against it, so cancel drops the request future exactly as asyncio task cancellation already does; the synchronous wait also watches for Ctrl-C. Python holds the reason, applies the final "was it cancelled?" check and raises `RequestCancelled`. One known gap: an upload the server has stopped reading is not released at once ([research.md](research.md) section 2).

## Technical Context

**Language/Version**: Rust (MSRV 1.85), Python 3.13+ including free-threaded 3.14t and 3.15t

**Primary Dependencies**: as 002 (pyo3 0.30.1, pyo3-async-runtimes 0.30.0, reqwest 0.13.5, tokio 1.54). Added: `tokio-util` (already in the tree), `h2` as a Python development dependency for the HTTP/2 test.

**Storage**: N/A

**Testing**: `cargo test`, pytest and pytest-asyncio against local scripted servers, `scripts/pipeline.py`

**Target Platform**: the 002 matrix

**Project Type**: library

**Performance Goals**: SC-001 (cancel returns within 100 ms), SC-005 (a token adds no more than 1 MiB over 10,000 requests), SC-007 (no event-loop stall under a burst of cancels), SC-008 (memory returns after cancelled downloads)

**Constraints**: never block the event loop; identical sync and async behaviour; calls without a token behave as in 002

**Scale/Scope**: 8 user stories of one to three tasks each

## Constitution Check

| Principle | Verdict | Note |
|---|---|---|
| I Secure by default | Pass | The reason never appears in messages or reprs |
| II Genuine cancellation | **Fails for one case; owner waiver per platform (research 2)** | Stalled uploads keep their connection about 30 s on Linux and unbounded on macOS and Windows (measured: still open after 600 s, 9 of 9 runs each). See Complexity Tracking |
| III Bounded resources | Pass, same exception | The held body is bounded by that same time on Linux |
| IV Predictable configuration | Pass | Per request only; one send path |
| V Clean public API | Pass | `CancelToken` and `RequestCancelled`; no Rust types exposed |
| VI Correct by design | Pass | Regression test for Dio's cancelled-while-queued stall (A-10), as far as 003 has queues |
| VII Test discipline | Pass | Normal, failure, race and leak tests |
| VIII Parity tracking | Pass | `docs/parity-matrix.md` updated |
| IX Quality gates | Pass | Existing pipeline |
| X Documented behaviour | Pass | `docs/client.md` gains a Cancellation section |

Re-checked after design: unchanged.

## Project Structure

### Documentation (this feature)

```text
specs/003-cancellation/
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
├── cancel.rs            # new: Token class; the "race against token and signals" helper
├── engine.rs            # take the token; watcher for an unread stream
├── exchange.rs          # nothing but what the helper wraps
└── error.rs             # RequestCancelled, Kind::Cancelled

python/hyperly/
├── _cancel.py           # new: CancelToken
├── _client.py           # cancel_token option, early and final checks
├── _models.py           # stream reads after cancel
└── __init__.py, _native.pyi

tests/support/server.py  # held-open and never-reads routes, close records
scripts/probe_stalled_upload.py, .github/workflows/probe-stalled-upload.yml  # measures stalled-upload release time per OS
tests/integration/test_cancel_*.py
docs/client.md, docs/parity-matrix.md
```

**Structure Decision**: 002's layout, one new module on each side.

## Delivery order

1. Foundation: token, the race helper, `RequestCancelled`, held-open server.
2. Stories 1 to 4 (P1).
3. Stories 5 to 7 (P2).
4. Story 8 (P3), then CI on every platform, including the stalled-upload measurement on macOS and Windows.

## Dependencies

002 is not merged and its CI run (T083) is open. 003 branches from it; changes there must be brought across.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle II: a stalled upload's connection is not released at once (owner waiver 2026-12-12, per platform: Linux about 30 s, macOS and Windows unbounded) | reqwest exposes neither the connection task nor the socket (its connector's `Conn` is private), and socket options do not bound a zero-window stall on macOS or Windows | Driving hyper directly would replace the transport built in 001 and 002 (research 2, option C). Mitigation in 003: the request body is released when the request ends (T036). The socket fix is a separate follow-up feature (T039). Principle III: the leak is documented per platform with an operator note (T038). No constitution amendment is needed. |
