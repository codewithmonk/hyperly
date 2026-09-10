# Walking skeleton: behaviour reference

Hyperly here is a thin Python API over a Rust HTTP engine, built to prove the Python → Rust → network → Python path. It is unrelated to the `hyper` Rust crate and to the old `hyper` Python package. **Not for untrusted URLs:** SSRF protection is deferred to a later feature; the skeleton fetches whatever URL it is given.

| Setting | Value |
|---|---|
| Per-request timeout | 30 s (`timeout=`, > 0 and at most one year) |
| Body limit | 64 MiB (`max_body_size=`, 0 to 2**64-1); a body exactly at the limit succeeds |
| Connection pool | 16 idle connections per host, 30 s idle timeout |
| Response header cap | reqwest/hyper default of 100 headers (not changed, not tested here) |
| Tokio worker threads | one per CPU core (Tokio default), shared by every client in the process |
| Redirects | never followed; a 3xx is returned as-is |
| Proxy | none; environment proxy variables are ignored |
| Non-2xx | returned as a normal `Response` |

## Errors
`TransportError` is the catch-all for anything that goes wrong talking to the server, including TLS certificate rejection and a body cut off mid-stream (never a short body). `DnsError`, `ConnectError`, `TimeoutError` refine it; `InvalidRequestError` and `BodyTooLargeError` do not derive from it. Messages contain the category and host only, never userinfo, path, query or header values.

## Trust roots
HTTPS is verified against the operating-system trust store (rustls platform verifier); there is no option to change it. On minimal Linux images without a CA package (for example a bare Alpine) HTTPS fails with a certificate error: install `ca-certificates`. On Linux, `SSL_CERT_FILE` is honoured, which the test suite uses to trust a throwaway CA.

## Threads, event loops, fork
- `AsyncClient.get` never blocks the event loop. `Client.get` releases the interpreter lock while waiting, so other threads run; called inside a running loop it works but blocks that loop for the request's duration.
- A client may be shared between threads and tasks.
- Using a client in a forked child raises `HyperlyError`; create a new client after `fork`.
- Free-threaded builds supported: 3.14t and 3.15t (PyO3 0.29+ dropped 3.13t). Importing `hyperly` keeps the GIL disabled.
- Python ≥ 3.13 is required; installing on 3.12 is refused by the wheel metadata.

## Cleanup
`close()` / `aclose()` (or the context managers) drop the pool. An abandoned client is released when garbage-collected. The shared runtime does not delay interpreter exit.
