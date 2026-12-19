# Platform and runtime reference

Behaviour of requests and responses (methods, settings, timeouts, redirects, errors, pooling) is in [client.md](client.md), which replaces the walking-skeleton table that used to be here.

Hyperly is a Python API over a Rust HTTP engine. It is unrelated to the `hyper` Rust crate and to the old `hyper` Python package. **Not for untrusted URLs:** SSRF protection is a later feature; Hyperly fetches whatever URL it is given, and follows redirects.

| | |
|---|---|
| Proxy | none; environment proxy variables are ignored |
| Response header cap | 100 headers; more raise `TransportError` |
| Tokio worker threads | one per CPU core, shared by every client in the process |

## Trust roots
HTTPS is verified against the operating-system trust store (rustls platform verifier); there is no option to change it. On minimal Linux images without a CA package (for example a bare Alpine) HTTPS fails with a `TlsError`: install `ca-certificates`. On Linux, `SSL_CERT_FILE` is honoured, which the test suite uses to trust a throwaway CA.

## Threads, event loops, fork
- `AsyncClient` calls do not block the event loop while waiting. Sync calls release the interpreter lock while waiting, so other threads run; called inside a running loop they work but block that loop.
- A client may be shared between threads and tasks.
- Using a client in a forked child raises `HyperlyError`; create a new client after `fork`.
- Free-threaded builds supported: 3.14t and 3.15t. Importing `hyperly` keeps the GIL disabled.
- Python 3.13 or later is required; installing on 3.12 is refused by the wheel metadata.

## Cleanup
`close()` / `aclose()` (or the context managers) release the pool; see [client.md](client.md) for what happens to requests in progress. An abandoned client or unclosed stream is released when garbage-collected. The shared runtime does not delay interpreter exit.
