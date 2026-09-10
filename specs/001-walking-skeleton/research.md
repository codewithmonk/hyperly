# Research: Walking Skeleton

Date: 2026-12-09. Method: crates.io API, upstream changelogs and source on GitHub, devguide.python.org, PEP 803 text, AWS-LC-rs docs. **No Rust toolchain is installed in this environment, so nothing below was compiled or built.** Every "confirmed" means confirmed from upstream documentation or source, not by building Hyperly.

## 1. VERIFY items from the addenda that touch this feature

| Item | Verdict | Finding |
|------|---------|---------|
| **A-5** Python 3.10 EOL Oct 2026 | **Confirmed** | devguide.python.org/versions: 3.10 end-of-life **2026-10-01**. Supported: 3.11 (EOL 2027-10), 3.12 (2028-10), 3.13 (2029-10), 3.14 (2030-10), 3.15 (2031-10). **Python 3.15.0 was released 2026-10-09** (3.15.1 on 2026-10-21), so it is in the matrix. |
| **A-3** PyO3 free-threading claims | **Confirmed, with two corrections that change the plan** | (a) Confirmed: PyO3 added free-threaded support in 0.23 (`gil_used = false` opt-in); in 0.28.0 (2026-02-01) support became opt-out, i.e. modules are assumed thread-safe. (b) **Correction 1: PyO3 0.29.0 (2026-06-11) dropped Python 3.13t.** Its changelog: "Drop support for Python 3.13t (3.14t and above continue to be supported; CPython declared free-threading supported starting with Python 3.14)". (c) **Correction 2: the claim "free-threaded builds cannot use abi3 wheels" is outdated for Python 3.15+.** PEP 803 (Final, accepted 2026-03-30) adds `abi3t`, a stable ABI for free-threaded builds, wheel tag `abi3.abi3t`. PyO3 0.29 added `abi3t` / `abi3t-py315` features; maturin supports them (changelog: "Support pyo3 abi3t features on Python 3.15 and PyO3 0.29"). |
| **A-12** send timeout in reqwest | **Does not touch this feature; partly checked** | The skeleton sends a GET with no body, and FR-013 asks for a single per-request limit. reqwest 0.13 `ClientBuilder` exposes `timeout`, `read_timeout`, `connect_timeout` (source, `async_impl/client.rs`); I found no send-timeout method among the names searched. Defer the send-timeout design to the first feature that sends bodies. |
| A-7 (ECH), A-8 (CRL API surface), A-18 (DPoP), A-24 (GenAI attrs) | **Not verified** | Not touched by this feature (advanced TLS, auth and observability are out of scope). Still open for later features. (reqwest 0.13.3/0.13.4 changelogs mention CRL parsing and `tls_crls_only`, a hint for A-8 only.) |

Also in the addenda but needing a check for this feature: **A-1 aws-lc build targets** and **A-4 contextvars/cancellation**, covered in sections 3 and 5.

## 2. Decisions

### D-1 Dependency versions (latest stable on crates.io, 2026-12-09)
- Decision: `pyo3 0.30.1`, `pyo3-async-runtimes 0.30.0` (requires `pyo3 ^0.30`), `reqwest 0.13.5`, `tokio 1.54`, `maturin 1.16.0`. `rustls 0.23.x` and `aws-lc-rs` come in transitively through reqwest. MSRV: Rust 1.85 (required by both pyo3 0.30 and reqwest 0.13.5).
- Rationale: user-specified stack; versions are mutually compatible (pyo3-async-runtimes 0.30.0 changelog: "bump pyo3 version to 0.30").
- Alternatives: PyO3 0.28 (keeps 3.13t, but is two minors behind and contradicts the 3.15 `abi3t` path). Rejected.

### D-2 Free-threaded scope: 3.14t and 3.15t only (3.13t is not supported)
- Decision: "free-threaded builds" in FR-001 means **3.14t and 3.15t**. Python 3.13t is excluded because the chosen PyO3 no longer supports it and CPython itself called 3.13t experimental.
- This narrows the Clarifications answer ("Python 3.13+ ... plus free-threaded builds"). **Confirmed by the user on 2026-12-09**; the spec's Clarifications, FR-001 and Assumptions state it.

### D-3 Wheel matrix and ABI strategy
- Decision: (1) one `abi3-py313` wheel per platform for GIL builds (covers 3.13, 3.14, 3.15); (2) a version-specific `cp314t` wheel per platform for free-threaded 3.14; (3) for free-threaded 3.15, an `abi3t-py315` (`abi3.abi3t`) wheel if maturin can emit it alongside the abi3 wheel from one crate, otherwise a version-specific `cp315t`. Item (3) is a **spike** in the foundational work, because maturin's changelog shows recent fixes "around crates enabling abi3 and abi3t features".
- Rationale: smallest number of artifacts per platform while meeting the clarified scope. 8 platform targets × 3 wheels = about 24 wheels.
- Alternatives: version-specific wheels for every interpreter (5 interpreters × 8 targets = 40 wheels; slower CI, no benefit). abi3 has a small API-surface and speed cost; irrelevant at skeleton scale, to be re-measured before any performance claim.

### D-4 Python minimum and support window (A-5)
- Decision: minimum Python **3.13**. Support window: every CPython version that is not upstream end-of-life and is ≥3.13; a version is dropped from the matrix in the release after its upstream EOL date. `requires-python = ">=3.13"` so older interpreters are refused at install time (Story 1 scenario 3).

### D-5 reqwest feature set
- Decision: `default-features = false`, features `rustls` and `http2`. Defaults would add `system-proxy` (reads proxy environment variables; proxying is out of scope and would make tests environment-dependent) and `charset` (text decoding is out of scope). `query`, `form` and `json` are off by default in 0.13 and stay off. No compression features, so no automatic decompression (bodies are returned byte-for-byte, FR-005). `rustls` = aws-lc-rs provider + platform verifier (reqwest 0.13.0 changelog).
- Engine settings per client: `redirect::Policy::none()` (FR-012), `no_proxy()`, `pool_max_idle_per_host(16)` and `pool_idle_timeout(30 s)` (explicit documented bounds, constitution III), per-request `timeout` default 30 s (FR-013).

### D-6 Trust-root policy (A-1)
- Decision: default and only policy for this feature: **operating-system trust store via rustls-platform-verifier** (the reqwest 0.13 default; "rustls roots features removed, `rustls-platform-verifier` is used by default"). No knob; custom CA bundles are out of scope (advanced TLS). Documented in `docs/walking-skeleton.md`.
- Risk: on minimal Linux images (including Alpine) without a CA package, HTTPS fails with a certificate error. Documented; CI musl jobs install `ca-certificates`.
- **Open risk R-1**: a positive HTTPS test needs a certificate the OS store trusts. Loopback self-signed certificates will correctly be *rejected*, which is the FR-014 negative test. For the positive path, options are (a) a CI step installing a test CA into the OS store per platform, or (b) one opt-in smoke test against a public HTTPS host. I did not verify whether rustls-platform-verifier honours `SSL_CERT_FILE` on Linux. Decide in the bounded-responses-and-TLS story (spike B); default to (b) marked as network-optional.

### D-7 aws-lc toolchain per wheel target (A-1)
From the AWS-LC-rs requirements pages (non-FIPS, which is what reqwest uses):
| Target | Needs |
|--------|-------|
| Linux x86_64 / aarch64, glibc and musl | A C/C++ compiler only. CMake, Go and bindgen are never required for non-FIPS. |
| macOS x86_64 / arm64 | **Not read specifically.** The platform-support page says any target supported by AWS-LC and Rust works with only a C compiler. Treat as unconfirmed until the first CI run. |
| Windows x86_64 (MSVC) | C/C++ compiler plus NASM (recommended; avoidable with prebuilt NASM objects via `AWS_LC_SYS_PREBUILT_NASM=1`). |
| Windows aarch64 (MSVC) | clang-cl (Visual Studio "C++ Clang Compiler for Windows"); no NASM. |
- Decision: use `prebuilt-nasm` on Windows x86_64 to cut CI setup; install the clang-cl component on Windows arm64 runners.
- **Verdict on A-1 "confirm aws-lc builds on every target": confirmed on paper for Linux and Windows; macOS unconfirmed; none built.** The CI matrix is the real confirmation and is a gate (FR-016).

### D-8 Async bridge and contextvars (A-4)
- Decision: `pyo3_async_runtimes::tokio::future_into_py` on a process-wide Tokio multi-thread runtime registered with the crate's runtime initialiser.
- Findings from the crate source (main branch, 0.30): task locals are built with `TaskLocals::with_running_loop(py)?.copy_context(py)?`, i.e. the caller's context is copied at call time; the docs say contextvars are preserved when async Python functions are awaited inside the Rust future, but **synchronous Python callbacks do not see them** unless wrapped in `Context.run` (documented workaround). Cancelling the returned `asyncio.Future` cancels the Rust future (a `Cancellable` wrapper polls a cancel channel), and dropping a hyper/reqwest future closes its connection.
- This feature has no Python callbacks, so contextvars preservation is satisfied trivially and covered by a test (set a contextvar, await `get`, read it back). The `TaskLocals` hook point is documented for the interceptor feature.
- Not verified: that dropping the future frees the pooled connection promptly in every phase. The resource-cleanup test (Story 7) checks the common phases (connect and awaiting-headers); full per-phase cancellation belongs to the cancel-token feature.

### D-9 Sync path
- Decision: the sync call detaches the interpreter around the network wait (`Python::detach`, the 0.26+ name of `allow_threads`) and drives the shared runtime with `block_on` on the calling thread. Sync and async share one Rust core function so limits and error mapping cannot diverge (constitution IV).
- A sync call made from inside a running event loop is allowed and blocks that loop; documented (spec edge case). A call from a forked child is detected by PID check and raises `HyperlyError`.

### D-10 Error mapping
- Decision: validate URL (parse, `http`/`https` only) before touching the network → `InvalidRequestError`. Then map `reqwest::Error` in this order: `is_timeout()` → `TimeoutError`; `is_dns()` (**added in reqwest 0.13.5**) → `DnsError`; `is_connect()` → `ConnectError`; body/decode/other → `TransportError`. Body-size breach → `BodyTooLargeError`. Messages carry the failure category and host only, never userinfo, path or query (FR-009).
- Alternative: string-matching on error text. Rejected as brittle.

### D-11 Body handling and limits
- Decision: read with `Response::chunk()` in a loop, keeping a running total; reject early if `Content-Length` exceeds the limit; stop reading as soon as the limit is crossed. Default 64 MiB, per-call `max_body_size`. A body exactly at the limit succeeds. A mid-body disconnect surfaces as `TransportError`, never a short body.
- Headers: `reqwest` default of 100 headers per response (`http1_max_headers`) is kept and documented. Header names are `str` (ASCII); values are decoded as latin-1 (the HTTP obs-text convention), so no header can fail to decode; duplicates are preserved.

### D-12 Public API layering
- Decision: Rust exposes only a private module `hyperly._native` (an `Engine` class with blocking and awaitable `get`, plus the exception types). The public `Client`, `AsyncClient`, `Response` and `Headers` are plain Python in `python/hyperly/`, so no Rust type is public (constitution V) and type stubs are ordinary hints plus one `.pyi` for `_native`. `py.typed` ships.

### D-13 Test strategy
- Decision: `pytest` plus `pytest-asyncio`. A stdlib-only local server (threads and `asyncio` streams) can serve fixed responses, delays, silence, truncated bodies, large bodies and 302s. Dev-only dependency for generating the self-signed certificate (`trustme`); zero runtime Python dependencies (A-26). Rust-side unit tests via `cargo test` for error mapping and the size-limit logic.
- Resource-cleanup checks count open sockets, live threads and pending asyncio tasks before and after 1,000 mixed requests (SC-005). The event-loop check runs a 10 ms heartbeat and asserts max gap ≤ 50 ms (SC-004).

### D-14 Pipeline
- Decision: one entry point, `python scripts/pipeline.py [--platform-only]`, using only the standard library plus `uv`/`pip` and `maturin`: lint (ruff, rustfmt, clippy), type-check (mypy, stubs), `cargo deny` advisories, build wheel, install it in a fresh virtual environment, run pytest against the installed wheel. GitHub Actions runs the same script per matrix entry. Cached Rust builds (`Swatinem/rust-cache`) target the 15-minute-per-platform budget (SC-006).
- Not verified: current GitHub-hosted runner labels for macOS x86_64 and Windows arm64 in December 2026; confirm when writing the workflow.

## 2b. Spike results (implementation, 2026-12-10, Linux x86_64)

### Spike A result (D-3)
`pyo3` feature `abi3-py313` plus `maturin build --release -i <interpreter>` produced:
`hyperly-0.1.0-cp313-abi3-manylinux_2_38_x86_64.whl` (python3.13), `hyperly-0.1.0-cp314-cp314t-manylinux_2_38_x86_64.whl` (python3.14t) and `hyperly-0.1.0-cp315-cp315t-manylinux_2_38_x86_64.whl` (python3.15t). maturin warns "abi3 does not yet support CPython 3.14t/3.15t" and falls back to version-specific wheels, so **abi3t is not emitted yet**; the `cp315t` fallback is what ships. The abi3 wheel is refused on free-threaded interpreters (uv reports "requires a GIL-enabled interpreter"). The whole suite passed on 3.13, 3.14, 3.15 (abi3 wheel) and 3.14t, 3.15t (own wheels), and the GIL stayed disabled after import on both free-threaded builds.

### Spike B result (D-6, R-1)
Approach: a CI-independent test CA. `trustme` issues a certificate for 127.0.0.1; the test runs a child interpreter with `SSL_CERT_FILE=<ca.pem>`, and the platform verifier trusts it on Linux. Command: `pytest tests/integration/test_https_trusted.py` (passes). Linux only; skipped on macOS and Windows, where a CA would have to be installed into the OS store.

### Other findings
- `X25519MLKEM768` is offered by rustls's default aws-lc provider (`cargo test pq_hybrid_enabled` passes); no constitution deviation. `rustls 0.23.48` is a single version in the tree.
- US6 (T071): the heartbeat (1 s delay), 32 MiB-body, cancel, GIL-release and in-loop tests all passed first time; no blocking fix was needed.
- Only Linux x86_64 was built or run. Spike C, the macOS aws-lc check and runner labels are not done.

### Spike C result (D-7)
No throwaway workflow was needed: `ci.yml` built the crate on every target in [run 48409502063](https://github.com/codewithmonk/hyperly/actions/runs/48409502063) (2026-12-10).

| Target | Runner | Result |
|---|---|---|
| macOS x86_64 | `macos-15-intel` | pass |
| macOS arm64 | `macos-latest` | pass |
| Windows x86_64 (prebuilt NASM) | `windows-latest` | pass |
| Windows arm64 | `windows-11-arm` | pass, with no extra clang-cl install step |

Deviation from SC-004: `test_large_body_does_not_block_loop` failed twice on `macos-15-intel` / 3.15 (85 ms and 50.57 ms against 50 ms), so CI allows 100 ms on `macos-15-intel` only. Every other runner, including macOS arm64 (`macos-latest`), keeps 50 ms. **Open:** [run 48504315992](https://github.com/codewithmonk/hyperly/actions/runs/48504315992) then saw 146 ms on `macos-latest` / 3.15, and the `macos-15-intel` clean install took 250 s against SC-001's 120 s (other platforms: 2 to 7 s). Neither cause is known. [Run 48508472753](https://github.com/codewithmonk/hyperly/actions/runs/48508472753) passed every job, including both macOS 3.15 ones, so the arm64 gap is intermittent; the Intel clean install took 121 s, still over the budget. The [10-run repeat](https://github.com/codewithmonk/hyperly/actions/runs/48409509582) on Linux passed 10 of 10, 25 to 42 s per run.

## 3. Open items carried forward
1. R-1 positive-HTTPS test approach (D-6): **resolved**, Spike B above (Linux only).
2. maturin dual abi3 / abi3t emission (D-3): **resolved**, abi3-py313 + cp314t + cp315t; abi3t not emitted by maturin/PyO3 yet. Revisit when it is.
3. macOS aws-lc toolchain (D-7): **resolved**, builds on both macOS runners ([run 48409502063](https://github.com/codewithmonk/hyperly/actions/runs/48409502063)).
4. Runner labels (D-14): **resolved**, `macos-15-intel`, `macos-latest`, `windows-11-arm`, `ubuntu-24.04-arm` all ran jobs ([run 48409502063](https://github.com/codewithmonk/hyperly/actions/runs/48409502063)).
5. Spike C (Windows/macOS aws-lc builds): **resolved**, Spike C result above.

Sources: crates.io API (reqwest 0.13.5, pyo3 0.30.1, pyo3-async-runtimes 0.30.0); PyO3 CHANGELOG (0.28.0, 0.29.0); maturin Changelog 1.16.0; reqwest CHANGELOG and `client.rs`; pyo3-async-runtimes `generic.rs` and CHANGELOG; https://devguide.python.org/versions/; https://peps.python.org/pep-0803/; https://aws.github.io/aws-lc-rs/ (Linux, Windows, platform-support pages).
