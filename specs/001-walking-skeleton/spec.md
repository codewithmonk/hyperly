# Feature Specification: Walking Skeleton

**Feature Branch**: `001-walking-skeleton`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "Feature 001: walking skeleton for Hyperly. A Python package that can be installed from a built wheel, imports cleanly, and can perform a minimal asynchronous and synchronous GET request through the Rust engine and return status, headers and body. It must prove the end-to-end path: Python call, Rust engine, network, result back in Python, with errors surfacing as Python exceptions, with no event-loop blocking in the async path, and with a repeatable build and test pipeline on the target platforms."

## Purpose

This feature proves the thinnest end-to-end slice of Hyperly works and keeps working: a Python call reaches the native engine, the engine talks to the network, and the result returns to Python. It deliberately delivers almost no HTTP functionality. Its value is de-risking the Python/engine boundary, the packaging path and the build pipeline before any real feature is built on top.

## Clarifications

### Session 2026-12-09

- Q: Which OS, architectures and Python versions must the wheel install and pass the full suite on? → A: Python 3.13 and newer; Linux x86_64 and aarch64 (glibc and musl), macOS x86_64 and arm64, Windows x86_64 and arm64, plus free-threaded Python builds (3.14t and 3.15t only; see the confirmation below). (Resolves addenda section 9 items 1 and 2.)
- Q: Planning found PyO3 no longer supports Python 3.13t; is free-threaded scope 3.14t and 3.15t only? → A: Confirmed. Free-threaded builds covered: 3.14t and 3.15t; 3.13t is not supported.
- Q: What shape should the skeleton's public entry points take? → A: A `Client` (sync) and an `AsyncClient` (async) class, each exposing only `get()` and context-manager support, with no configuration options.
- Q: Which event loops must `AsyncClient` work on? → A: asyncio only; anyio and trio are out of scope for this feature. (Resolves addenda section 9 item 4 for this feature.)
- Q: What happens to redirect (3xx) responses in the skeleton? → A: Never followed; the 3xx response is returned as-is with its status and headers (including `Location`).
- Q: What is the default maximum response body size, and is it configurable? → A: 64 MiB by default, overridable per call through a `max_body_size` argument to `get()`; exceeding it raises a body-too-large exception.

## Foundational Prerequisites *(block every story; not user stories)*

- **F-1 Package and engine scaffold**: a buildable project containing a Python package and a native engine component that can be compiled together and imported. This is the only item that blocks every story.

Supporting work, delivered inside the first story that needs it rather than as a blocker for all: the controllable local test endpoint and test fixtures (with the first story that makes requests), and the test runner that exercises an installed wheel (with the install story). Early risk checks (wheel layout across Python builds, native crypto build on every platform) are tracked as a separate parallel track in the task list, not as stories.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install from a built wheel and import (Priority: P1)

A developer installs the built wheel into a clean Python environment and imports the package. The import succeeds with no compiler, no source checkout and no extra setup, and reports its version.

**Why this priority**: Nothing else can be used or tested the way users will use it until installation and import work.

**Independent Test**: Build the wheel, install it into a fresh isolated environment, run `import hyperly` and read the version. Delivers a verified distributable artifact.

**Acceptance Scenarios**:

1. **Given** a clean environment with only the wheel available, **When** the wheel is installed and the package imported, **Then** the import succeeds without warnings and a version string is available.
2. **Given** the package is installed, **When** the developer inspects its public names, **Then** only the intended public API is visible and no engine implementation types are exposed.
3. **Given** an environment whose Python version (older than 3.13) or platform the wheel does not support, **When** installation is attempted, **Then** installation is refused with a clear message instead of failing at import time.

---

### User Story 2 - Synchronous GET (Priority: P1)

A developer calls `Client.get()` with a URL and receives the response status code, headers and body.

**Why this priority**: Smallest complete proof of the Python → engine → network → Python path.

**Independent Test**: Request a known local endpoint and compare status, headers and body byte-for-byte with what the endpoint served.

**Acceptance Scenarios**:

1. **Given** an endpoint returning 200 with known headers and body, **When** a synchronous GET is made, **Then** the status is 200, the headers include those sent, and the body equals the served bytes exactly.
2. **Given** an endpoint returning a non-2xx status (e.g. 404 or 500), **When** a synchronous GET is made, **Then** the response is returned with that status and its body, and no exception is raised for the status alone.
3. **Given** a response header name sent in mixed case, **When** the developer looks it up in any casing, **Then** the value is found.
4. **Given** a response with an empty body, **When** a synchronous GET is made, **Then** the body is empty and the call succeeds.
5. **Given** a response body containing non-text binary bytes, **When** a synchronous GET is made, **Then** the bytes are returned unmodified.
6. **Given** an endpoint returning a 302 with a `Location` header, **When** a synchronous GET is made, **Then** the 302 response is returned with its `Location` header and no second request is made.

---

### User Story 3 - Asynchronous GET (Priority: P1)

A developer awaits `AsyncClient.get()` with a URL and receives the same status, headers and body as the synchronous call.

**Why this priority**: Async is the primary way Hyperly is meant to be used; the skeleton must prove it, not defer it.

**Independent Test**: Await a GET against the same local endpoint as Story 2 and assert identical results.

**Acceptance Scenarios**:

1. **Given** an endpoint with known content, **When** an asynchronous GET is awaited, **Then** the status, headers and body equal those returned by the synchronous GET for the same endpoint.
2. **Given** several asynchronous GETs started together, **When** all are awaited, **Then** each receives its own correct response with no cross-contamination.
3. **Given** the asynchronous call is made from an application already running an event loop, **When** awaited, **Then** it works without requiring any extra loop setup.

---

### User Story 4 - Failures surface as Python exceptions (Priority: P2)

When a request cannot complete, the developer gets a Python exception they can catch, with a message that says what went wrong, rather than a crash, a hang, or a silent bad value.

**Why this priority**: A client that hides or crashes on failure is unusable; the error path crossing the boundary is as important to prove as the success path.

**Independent Test**: Trigger each failure mode against the local endpoint or an unusable address and assert the exception type and message, for both sync and async calls.

**Acceptance Scenarios**:

1. **Given** a hostname that does not resolve, **When** a GET is made (sync or async), **Then** a Python exception is raised that identifies a name-resolution failure.
2. **Given** a port with nothing listening, **When** a GET is made, **Then** a Python exception is raised that identifies a connection failure.
3. **Given** an endpoint that accepts the connection but never responds, **When** a GET is made with a short time limit, **Then** a Python exception is raised that identifies a timeout, within a reasonable margin of that limit.
4. **Given** a malformed URL or unsupported scheme, **When** a GET is made, **Then** a Python exception is raised before any network activity.
5. **Given** any failure, **When** the exception is caught, **Then** it belongs to a single common base exception type for the library, and the process remains healthy for further requests.

---

### User Story 5 - Bounded responses and verified HTTPS (Priority: P2)

A developer fetching from an untrusted or misbehaving server is protected: responses are capped in size, and HTTPS connections are only accepted for certificates the operating system trusts.

**Why this priority**: The constitution forbids unbounded buffering and insecure TLS defaults; both must hold from the first release, but neither blocks basic GET.

**Independent Test**: Serve an oversized body and a self-signed HTTPS endpoint from the local test endpoint; confirm refusal, and confirm a correctly trusted HTTPS endpoint succeeds.

**Acceptance Scenarios**:

1. **Given** a response larger than the body-size limit, **When** a GET is made, **Then** a body-too-large exception is raised without buffering the whole body.
2. **Given** a response exactly at the limit, **When** a GET is made, **Then** it succeeds with the full body.
3. **Given** a response whose declared length exceeds the limit, **When** a GET is made, **Then** it is refused before any body bytes are read.
4. **Given** an HTTPS endpoint with a certificate the system does not trust, **When** a GET is made, **Then** the call fails with a transport error and no response is returned.
5. **Given** an HTTPS endpoint with a certificate the system trusts, **When** a GET is made, **Then** the response is returned.

---

### User Story 6 - Async path never blocks the event loop (Priority: P2)

While an asynchronous GET is in flight, other tasks on the same event loop keep running on time.

**Why this priority**: Blocking the loop would defeat the purpose of an async client and is a classic failure at native boundaries; it must be proven at the skeleton stage.

**Independent Test**: Run a heartbeat task ticking on a fixed interval while awaiting a slow response from the local endpoint; measure the largest gap between ticks.

**Acceptance Scenarios**:

1. **Given** an endpoint that delays its response by one second, **When** an asynchronous GET is awaited alongside a heartbeat task, **Then** the heartbeat keeps ticking throughout, with no gap exceeding a small multiple of its interval.
2. **Given** a large response body, **When** it is received asynchronously alongside a heartbeat task, **Then** the heartbeat is not stalled for the duration of the transfer.
3. **Given** the awaiting task is cancelled by the application, **When** the cancellation occurs, **Then** the awaiting code stops promptly and the event loop is left healthy. (Aborting the underlying network operation is out of scope here; see Out of Scope.)

---

### User Story 7 - Repeatable build and test pipeline (Priority: P2)

A maintainer runs one documented command (locally or in CI) that builds the wheel, installs it into a clean environment and runs the full test suite against the installed wheel, on every target platform, with the same result each time.

**Why this priority**: The skeleton's lasting value is a trustworthy pipeline; every later feature merges through it.

**Independent Test**: Trigger the pipeline twice on an unchanged commit and compare outcomes; deliberately break a test and confirm the pipeline fails.

**Acceptance Scenarios**:

1. **Given** a clean checkout, **When** the pipeline runs, **Then** it produces a wheel for each target platform and runs the tests against each installed wheel.
2. **Given** an unchanged commit, **When** the pipeline is run twice, **Then** both runs reach the same pass/fail result.
3. **Given** a failing test or a failing type or lint check, **When** the pipeline runs, **Then** it fails and reports which step failed.
4. **Given** a developer without prior project knowledge, **When** they follow the written instructions, **Then** they can reproduce the pipeline locally for their own platform.

---

### User Story 8 - Clean resource release (Priority: P3)

After requests complete, fail, or are abandoned, no connections, tasks or background workers are left running, and the process can exit normally.

**Why this priority**: The constitution requires cleanup tests for every feature; leaks found late in a native boundary are expensive.

**Independent Test**: Perform many successful and failed requests in a loop, then verify that open connections, tasks and threads return to their starting counts and the process exits without hanging.

**Acceptance Scenarios**:

1. **Given** a batch of completed synchronous and asynchronous requests, **When** they all finish, **Then** no open connections, pending tasks or extra worker threads remain beyond the baseline.
2. **Given** a batch of failed requests, **When** the exceptions have been handled, **Then** the same resources have been released.
3. **Given** a script that makes a request and then ends, **When** it reaches its end, **Then** the interpreter exits promptly without hanging.

---

### Edge Cases

- Very large response body: reading stops at the limit and a body-too-large exception is raised (FR-011); a body exactly at the limit succeeds.
- Response with many or duplicate-named headers: all values are preserved and none are silently dropped.
- Response body that is not valid text in any encoding: returned as raw bytes without error.
- Server closes the connection mid-body: surfaces as an exception, never a truncated body reported as success.
- Synchronous GET called from inside a running event loop: behaviour is defined and documented rather than deadlocking.
- Request made from a forked child process: fails with a clear exception rather than crashing.
- Redirect responses (3xx): returned as-is, never followed (FR-012).
- Concurrent synchronous calls from multiple threads: each call completes correctly and independently.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The project MUST produce an installable wheel for each target platform, and the package MUST import cleanly from that wheel in a fresh environment with no build tools present. Target platforms: Python 3.13 and newer, on Linux (x86_64 and aarch64; glibc and musl), macOS (x86_64 and arm64) and Windows (x86_64 and arm64), for standard Python builds and for free-threaded builds of 3.14 and 3.15.
- **FR-002**: The package MUST expose its version and a minimal public surface; no engine implementation types may be reachable from the public API.
- **FR-003**: Developers MUST be able to perform a synchronous GET through a `Client` (usable as a context manager, no constructor options) given an absolute URL and receive an object exposing the status code, headers and body.
- **FR-004**: On asyncio, developers MUST be able to perform an asynchronous GET through an `AsyncClient` (usable as an async context manager, no constructor options) given an absolute URL and receive the same result type as the synchronous call.
- **FR-005**: Response bodies MUST be returned as raw bytes, byte-for-byte as received, with no transformation.
- **FR-006**: Response header lookup MUST be case-insensitive and MUST preserve multiple values for the same header name.
- **FR-007**: A non-2xx status MUST NOT by itself raise an exception; it is returned as a normal response.
- **FR-008**: Every failure to obtain a response MUST surface as a Python exception derived from a single library base exception, distinguishing at least: name-resolution failure, connection failure, timeout, invalid request (malformed URL or unsupported scheme), and body too large. Further hierarchy refinement is deferred.
- **FR-009**: Exceptions MUST carry a human-readable message naming the failed URL host and the failure category, and MUST NOT include credentials.
- **FR-010**: The asynchronous path MUST NOT block the caller's event loop for the duration of DNS, connection, transfer or response handling; the synchronous path MUST NOT hold the interpreter's global lock while waiting on the network.
- **FR-011**: Response body size MUST be bounded. The default limit is 64 MiB and a caller MAY override it per call with `max_body_size`. When a body exceeds the limit the call MUST raise a body-too-large exception and stop reading, rather than exhaust memory or return a truncated body. The limit applies equally to sync and async calls.
- **FR-012**: Redirect (3xx) responses MUST NOT be followed; they MUST be returned unchanged with their status and headers, including `Location`. Redirect following is deferred to a later feature.
- **FR-013**: A single time limit per request MUST be supported so failure tests and users can avoid indefinite waits; the default MUST be finite and documented.
- **FR-014**: HTTPS URLs MUST work with certificate verification enabled by default and MUST NOT be silently downgraded or have verification disabled; no option to disable verification is provided in this feature.
- **FR-015**: Requests MUST release all connections and background resources on completion, failure or abandonment, and MUST NOT prevent normal interpreter exit.
- **FR-016**: The build and test pipeline MUST build the wheel, install it into a clean environment, and run the full automated suite against the installed wheel, on every target platform, reporting pass/fail per step.
- **FR-017**: The pipeline MUST be repeatable: the same commit yields the same outcome, and it is runnable both locally and in continuous integration from the same documented entry point.
- **FR-018**: Type checking and lint checks MUST be part of the pipeline and MUST fail it when violated.
- **FR-019**: The automated suite MUST include normal-path, failure, concurrency and resource-cleanup tests for the behaviour in this feature, running against a local controllable endpoint and not the public internet.
- **FR-020**: This feature MUST create the initial parity-matrix document with the entries it touches, and document its behaviours, defaults and limits.

### Key Entities

- **Response**: the result of a completed request. Attributes: `status_code`, `headers`, `content` (raw bytes).
- **Headers**: ordered, case-insensitive name to one-or-more values mapping belonging to a response.
- **Library errors**: the common base exception `HyperlyError` and its few failure-category subtypes, each carrying category, host and message.
- **Build artifact**: a wheel for one platform/Python combination, plus the record of the pipeline run that produced and tested it.
- **Local test endpoint**: a controllable HTTP service used only by tests, able to serve fixed responses, delays, large bodies, mid-body disconnects and silence.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On every target platform, a clean-environment job can go from a downloaded wheel to a successful first GET in under 2 minutes, with no compiler or source checkout; the time is measured in the pipeline.
- **SC-002**: 100% of responses served by the local test endpoint (status, headers, body bytes) are reproduced exactly by both synchronous and asynchronous calls across the test matrix.
- **SC-003**: Each defined failure mode (unresolvable host, refused connection, timeout, invalid URL, truncated body) produces a catchable library exception in 100% of test runs, with no hangs and no process crashes.
- **SC-004**: While a one-second slow request is in flight, a concurrent 10 ms heartbeat task on the same event loop never experiences a gap larger than 50 ms.
- **SC-005**: After 1,000 sequential mixed successful and failed requests, open connections, pending tasks and worker threads return to their starting counts, and the process exits within 2 seconds of finishing.
- **SC-006**: The pipeline yields the same pass/fail outcome on 10 consecutive runs of an unchanged commit (no flaky tests), and finishes in under 15 minutes per platform.
- **SC-007**: A new contributor can reproduce the full pipeline for their own platform from the written instructions alone, in under 30 minutes.

## Out of Scope

Redirect following, configuration merging, interceptors, cancel tokens (and therefore genuine cancellation of the underlying network operation), transformers and response decoding beyond raw bytes, multipart, cookies, proxy, advanced TLS (custom CAs, client certificates, pinning), SSE, retry, caching, HTTP/3. Also out of scope: behaviour of requests started during interpreter shutdown, explicit IPv4 or IPv6 preference (engine defaults apply), HTTP methods other than GET, event loops other than asyncio (anyio, trio), request bodies, query-parameter serialization, base URLs, client configuration options and connection-pool tuning, and streaming responses.

## Assumptions

- Product behaviour follows `docs/hyperly-product-spec.md`; `docs/hyperly-addenda.md` overrides the product spec where they differ and was applied during planning. `docs/hyperly-decisions.md` is empty, so no recorded decisions constrain this feature.
- Decisions deferred to later features (full exception hierarchy, response-object API, client configuration) may change the shapes introduced here; the skeleton's public surface is explicitly provisional.
- Only HTTP/1.1 behaviour is verified in this feature; protocol negotiation is left to engine defaults.
- Free-threaded support: free-threaded builds need their own wheels for Python 3.14, while Python 3.15 offers a stable ABI for free-threaded builds (PEP 803, addenda A-3 as corrected in research.md). Planning found that the chosen PyO3 release no longer supports Python 3.13t (CPython itself treated 3.13t as experimental), so free-threaded coverage is 3.14t and 3.15t (confirmed; see research.md D-2). Thread-safety of every shared object introduced here is documented.
- Tests use only a local endpoint (plus loopback TLS for FR-014 where needed) and require no internet access.
- Module-level convenience functions are not provided in this feature.
- Context-manager support (FR-003, FR-004) is delivered with resource release (User Story 8), since its purpose is to release resources; stories 2 and 3 use plain client objects.
- The constitution's principles (secure defaults, bounded resources, test discipline, parity tracking) apply to this feature and are verified in planning's Constitution Check.
