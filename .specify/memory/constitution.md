<!--
Sync Impact Report (scratch; remove before commit)
- Version change: (blank template) → 1.0.0
- Modified principles: none renamed; all template placeholders replaced
- Added sections: Principles I–X, Engineering Constraints, Development Workflow & Quality Gates, Governance
- Removed sections: none
- Deferred / follow-up TODOs:
  - docs/hyperly-product-spec.md does not exist; docs/hyperly-addenda.md is empty. Principles come from
    the user's brief only. Re-check against the spec and addenda when they land.
  - Addendum A-10 (known Dio defects) is unavailable; Principle VI is stated generically.
  - docs/hyperly-decisions.md left untouched (empty by instruction).
  - docs/parity-matrix.md does not exist yet; create it with the first feature.
-->
# Hyperly Constitution

Hyperly is a Rust-powered, Dio-inspired HTTP client for Python. Where `docs/hyperly-addenda.md`
conflicts with the product specification, the addenda win.

## Core Principles

### I. Secure by Default
Every default MUST be the safe choice; weakening security requires explicit, per-client opt-in.
- Certificate verification MUST NOT be disabled by default.
- Credentials, tokens and cookies MUST NOT be logged, and MUST NOT be forwarded cross-origin
  (including redirects) without explicit opt-in. Logging MUST redact them.
- Post-quantum hybrid key exchange MUST remain enabled by default.
- SSRF protection MUST be available as a built-in, documented policy.

Rationale: an HTTP client sits on the trust boundary; insecure defaults get shipped unchanged.

### II. Genuine Cancellation
Cancelling an operation MUST abort the underlying network operation and release its connection
in every phase (DNS, connect, TLS, send, wait, receive, streaming). Cancellation errors MUST be
distinct from network failures and MUST NOT be retried as failures.

Rationale: cancellation that only abandons the Python awaiter leaks sockets and server work.

### III. Bounded Resources
- Request and response bodies MUST NOT be buffered without a bound.
- Streaming MUST apply backpressure end to end.
- Large uploads and downloads MUST stream; whole files MUST NOT be loaded into memory.
- Every buffer, queue and pool MUST have a documented limit.

### IV. Predictable Configuration
Precedence is request-level > client-level > library defaults. Merge rules for headers, query
parameters, auth and timeouts MUST be documented and tested, and MUST be identical across
every entry point (sync, async, streaming).

### V. Clean Public API
- Rust types and implementation details MUST NOT leak into the Python API.
- The API MUST be idiomatic Python: type hints, context managers, async iterators, standard
  `logging`, and Python exceptions.
- Errors MUST form a structured hierarchy distinguishing at least: connection, DNS, TLS, timeout,
  cancellation, redirect, status, request-construction and serialization errors.

### VI. Correct by Design, Not a Copy of Reference Defects
Where the Dio reference or addendum A-10 lists a known defect, Hyperly MUST be correct by design
and carry a regression test named for that defect. Deliberate differences from Dio MUST be
documented (see Principle VII).

### VII. Test Discipline (NON-NEGOTIABLE)
Every feature MUST ship with:
- normal-path tests;
- failure and edge-case tests;
- concurrency tests;
- resource-cleanup tests (connections, file handles, tasks released);
- performance or memory checks where the feature affects them;
- documentation of deliberate differences from Dio.

### VIII. Parity Tracking
`docs/parity-matrix.md` MUST list each Dio feature with: Hyperly equivalent, API status, engine
status, test status and known differences. Every feature change MUST update it in the same PR.

### IX. Quality Gates
Type checking and linting MUST pass. Performance claims MUST be backed by benchmarks against
competing Rust-backed Python clients with documented methodology. No feature merges without
passing tests.

### X. Documented Behaviour
Every user-visible behaviour, default and timeout boundary MUST be documented. A feature is not
done until its behaviour, defaults and failure modes are documented.

## Engineering Constraints

- Core engine in Rust; the Python layer exposes the public API only (Principle V).
- Dependencies in either language MUST be justified; security-relevant dependencies MUST be
  tracked for advisories.
- docs/hyperly-decisions.md records decisions only when explicitly made; it MUST NOT be filled
  with invented decisions.

## Development Workflow & Quality Gates

- Each feature follows the Spec Kit flow: specify → plan → tasks → implement.
- Each plan MUST include a Constitution Check against Principles I–X; violations require
  written justification in the plan.
- A PR is mergeable only when tests, type checking and linting pass, the parity matrix is
  updated, and documentation is updated.
- Behaviour-affecting performance changes MUST include benchmark results.

## Governance

This constitution supersedes other practices. Amendments require a PR that updates this file,
states rationale, and lists any dependent artifacts needing follow-up. Versioning is semantic:
MAJOR for removed or redefined principles, MINOR for added or materially expanded principles,
PATCH for clarifications. All PRs and reviews MUST verify compliance; complexity and any
principle deviation MUST be justified in writing.

**Version**: 1.0.0 | **Ratified**: 2026-12-09 | **Last Amended**: 2026-12-09
