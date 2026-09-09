# Hyperly: Addenda to the Product Specification

Status: draft, as of 2026-12-09. Read together with `docs/hyperly-product-spec.md`.
This file adds requirements and corrections found after reviewing the original spec against the current (late 2026) ecosystem. Where this file and the product spec disagree, this file wins until the spec is updated.

Each item has an ID (A-n) so specs, plans and tests can reference it. Items marked VERIFY rest on knowledge that was not confirmed against a current source and must be checked during planning.

---

## 1. Corrections to the technology assumptions (product spec section 5)

**A-1. reqwest 0.13 is the baseline.** Since reqwest 0.13 (Dec 2025), rustls is the default TLS backend, the rustls crypto provider defaults to aws-lc instead of ring, and trust roots come from rustls-platform-verifier by default. Consequences for Hyperly:
- Define an explicit trust-root policy: system store, bundled roots, custom CA bundle, or a combination. Document the default and how to change it.
- Confirm aws-lc builds on every wheel target (manylinux, musllinux, macOS x86_64 and arm64, Windows x86_64 and arm64). Record any native toolchain needs.

**A-2. HTTP/3 is still gated.** In reqwest 0.13 the `http3` feature exists but still requires the `reqwest_unstable` cfg. Keep HTTP/3 behind an opt-in flag, but design the transport layer now for Alt-Svc discovery, QUIC-versus-TCP selection and automatic fallback (see A-14).

**A-3. PyO3 and free-threaded Python.**
- CPython 3.14 officially supports the free-threaded build. PyO3 supports it (since 0.23) and, since 0.28, assumes extension modules are thread-safe by default.
- The free-threaded build cannot use abi3 wheels, so version-specific wheels are required for it. The wheel matrix must be planned accordingly.
- The spec must state whether free-threaded wheels are in scope. This is an open decision (section 7).
- Every shared object exposed to Python (clients, cookie jars, cancel tokens, interceptor registries) must have documented thread-safety guarantees.

**A-4. Async bridge.** Use `pyo3-async-runtimes` (tokio feature) for the asyncio and Tokio bridge. Requirements:
- Python callbacks, interceptors and progress hooks must run with the caller's contextvars context preserved (needed for OpenTelemetry and request-scoped state).
- asyncio task cancellation must drop or abort the Rust future and release its connection (ties to cancellation, A-9).
- Whether anyio and trio are supported, or asyncio only, is an open decision (section 7).

**A-5. Python version policy.** The spec must state a minimum Python version and a support window. VERIFY: Python 3.10 reaches end of life in October 2026.

---

## 2. Cryptography and TLS additions (product spec section 2.18)

**A-6. Post-quantum key exchange.**
- rustls has enabled the hybrid X25519MLKEM768 key exchange by default since 0.23.27 (aws-lc-rs provider), and major browsers and TLS libraries negotiate it by default.
- Expose a key-exchange policy: prefer hybrid (default), classical only, or require post-quantum (compliance mode).
- Expose the negotiated key-exchange group and cipher suite per response (for example `response.tls_info`), so users can audit it.
- Provide a documented fallback switch. Hybrid key exchange has caused handshake failures with some middleboxes; users need a supported way to disable it per client.
- Post-quantum certificate signatures (ML-DSA) are experimental in rustls and unusable on the public web PKI. Track them; support them only for private PKI and mutual TLS, behind an explicit opt-in.

**A-7. Encrypted Client Hello (ECH).**
- ECH is RFC 9849 (March 2026). rustls has had client-side ECH support (initially experimental). VERIFY current maturity in the rustls version in use.
- ECH needs the ECH configuration from DNS (HTTPS resource records), so it depends on the DNS work in A-15.
- Provide: ECH off, opportunistic (use when published) and required modes. Support GREASE ECH. Define behaviour on ECH rejection and retry-config handling.

**A-8. Revocation and trust.**
- Expose certificate revocation checking (CRL support exists in reqwest; VERIFY the exposed API surface). Define whether revocation checking is off, best-effort or strict by default.
- Keep certificate pinning as an advanced opt-in. Add pin-rotation and failure-mode documentation as already required.
- Never disable certificate verification by default (unchanged).

---

## 3. Cancellation and Dio-defect fixes (product spec sections 2.3, 2.4)

**A-9. Genuine cancellation (strengthened).** Cancellation must abort the underlying operation and free the connection in every phase: queued, DNS, connect, TLS, sending, awaiting headers, receiving the body, streaming. Test each phase.

**A-10. Queued interceptors must never stall the queue.** Dio's own changelog records these defects in QueuedInterceptor, and Hyperly must not reproduce them:
- A request cancelled while its interceptor callback is still pending (never calls next, resolve or reject) blocked the queue forever.
- A synchronous exception thrown inside an interceptor callback hung the queue indefinitely.
- Rejecting with "continue to following error interceptors" did not continue in queued mode.

Required behaviour:
- A cancelled request releases its queue slot immediately.
- An exception in any interceptor callback is converted into a structured error and the queue advances.
- An interceptor callback that never completes is bounded by a configurable per-callback timeout (default documented).
- Each of the three cases above has a regression test, plus a stress test with many concurrent cancelled and failing requests.

**A-11. Empty-body semantics.** Define exactly what `response.data`, `response.text`, `response.json()` and `response.content` return for 204, 205, 304, HEAD and zero-length 200 responses, per `ResponseType`. Dio changed this behaviour repeatedly (empty responses became null), so document it and test it.

**A-12. Send timeout.** The spec requires a send timeout and cancellation while sending. VERIFY: reqwest exposes connect, read and total timeouts but, as far as known, no send timeout. Plan a body-wrapper or custom-layer approach and define precisely when each timeout starts and stops.

---

## 4. Protocol and transport additions

**A-13. HTTP/2 priority.** Dio's core has no HTTP/2 (it is a separate adapter), but reqwest supports HTTP/2 over ALPN. Treat HTTP/2 as baseline behaviour from the first release rather than a P3 item. Keep the advanced items (stream-level tuning, flow-control knobs) in P3.

**A-14. Alt-Svc and protocol selection.** Design the transport layer for protocol negotiation and fallback: HTTP/1.1, HTTP/2, HTTP/3 (when enabled), with Alt-Svc caching.

**A-15. DNS layer (missing from the original spec).** Provide a resolver abstraction:
- Custom resolver hook, DNS-over-HTTPS and DNS-over-TLS options, HTTPS/SVCB record lookup (needed for ECH and HTTP/3 discovery).
- Happy Eyeballs (IPv4 and IPv6 racing) with documented timings.
- Resolved-address pinning for the connection lifetime (needed by A-17).
- Document how DNS interacts with proxies (remote versus local resolution).

**A-16. Compression and misc wire features (missing from the original spec).**
- Response decompression: gzip, deflate, brotli, zstd; the Accept-Encoding policy; optional request-body compression.
- Unix domain socket transport (local daemons, sidecars).
- HTTP trailers and `Expect: 100-continue` handling.
- Decompression-bomb limits (maximum decompressed size and ratio).

---

## 5. Security additions

**A-17. Built-in SSRF protection (opt-in policy).**
- Validate the destination IP at connect time: after DNS resolution and immediately before the connection is made. Do not rely on checking the hostname beforehand, which DNS rebinding defeats.
- Default deny list when the policy is enabled: loopback, private (RFC 1918), link-local including cloud metadata addresses, unique-local IPv6, IPv4-mapped IPv6, and other reserved ranges. Allow-list and custom-validator hooks.
- Re-validate on every redirect hop and on every retried or replayed connection.
- Provide a distinct exception type so applications can tell an SSRF block from a network failure.

**A-18. Request signing and modern authentication.**
- Optional HTTP Message Signatures (RFC 9421) signing support, including Content-Digest handling.
- Opt-in OAuth2 helpers (client-credentials with token caching and refresh, built on the queued-interceptor mechanism). Token refresh remains explicit and opt-in, as the original spec requires.
- DPoP (RFC 9449): VERIFY scope and decide whether to include.

**A-19. Redirect hardening (additions).** Strip payload headers when a redirect changes the method to GET. Evaluate the scheme and policy action only when actually following. Strip Authorization, Cookie and Proxy-Authorization on cross-origin redirects unless explicitly allowed. Never downgrade https to http silently.

---

## 6. AI and streaming workloads

**A-20. First-class Server-Sent Events (SSE).**
- W3C-compliant parser; async and sync iterators of typed events (`event`, `data`, `id`, `retry`).
- Optional auto-reconnect honouring the server's `retry` field and `Last-Event-ID`, with exponential backoff and jitter and a maximum attempt count.
- Inspect the response (status, content type) before iterating, so error responses are not parsed as events.

**A-21. Streaming-friendly timeouts.** Separate three timers: time to first byte, idle time between chunks, and total deadline. Long LLM streams need a generous total deadline with a strict idle timeout.

**A-22. NDJSON and incremental JSON streaming.** Iterate newline-delimited JSON responses without buffering the whole body.

**A-23. Cancellation closes the stream.** Cancelling or exiting an SSE or streaming iteration must close the underlying connection promptly, so the server stops generating.

**A-24. Observability for AI calls (optional module).** OpenTelemetry client spans with request correlation; VERIFY whether to emit the GenAI semantic-convention attributes for LLM API calls.

---

## 7. Python ecosystem and packaging

**A-25. Testing support (ships with the library).** Mock transport and a pytest helper to stub requests; a transport that calls ASGI and WSGI apps in-process; recorded-response helpers are optional. Competing Rust-backed clients already ship these.

**A-26. Typing and packaging.** Full type hints and a `py.typed` marker, stub files for the compiled module, zero required Python runtime dependencies, wheels for all major platforms, signed or attested releases via Trusted Publishing.

**A-27. Resilience extras (optional modules, after retry).** Per-host concurrency limits, client-side rate limiting, circuit breaker, idempotency-key helper. Retry behaviour must respect Retry-After and never replay non-idempotent requests without an explicit policy (unchanged from the original spec).

---

## 8. Competitive context (for planning, not requirements)

Rust-backed Python HTTP clients already exist: httpxr (an httpx-compatible port), pyreqwest (free-threading, mocking, ASGI), httpr and others. Hyperly's differentiators should be: Dio-style interceptors including queued ones, genuine cancellation with CancelToken, a clean transport abstraction, first-class SSE and streaming, and built-in security controls (SSRF guard, post-quantum and ECH policy). Benchmark against these libraries, not only against Dio. Treat vendor-published benchmark claims with caution and re-measure.

---

## 9. Open questions (not decided; to be resolved during planning)

1. Minimum supported Python version and support window.
2. Ship free-threaded (3.14t) wheels from the first release?
3. Provide an httpx compatibility shim, or keep a Dio-style API only?
4. asyncio only, or also anyio and trio?
5. Publish a public Rust crate named `hyperly`, or keep the engine internal?
6. DPoP and OpenTelemetry GenAI attributes: in or out of scope?

Naming note for the README (not a decision): Hyperly is unrelated to the `hyper` Rust crate and the older Python `hyper` HTTP/2 client; say so explicitly to avoid confusion.
