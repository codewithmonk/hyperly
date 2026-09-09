# Data Model: Walking Skeleton

All types are immutable value objects; none persists. Public types live in `python/hyperly/`; the engine in Rust returns only primitives (see `contracts/python-api.md`).

## Response
Result of a completed request (any HTTP status).

| Field | Type | Rules |
|-------|------|-------|
| `status_code` | `int` | 100-599 as received; any status is a normal response (FR-007). 3xx is never followed (FR-012). |
| `headers` | `Headers` | See below. |
| `content` | `bytes` | Raw body, byte-for-byte (FR-005). `b""` for empty bodies, including 204, 205, 304 (addenda A-11, partial). Never longer than the body-size limit. |

## Headers
Read-only mapping of header name to one-or-more values (FR-006).
- Lookup is case-insensitive (`headers["content-type"]` equals `headers["Content-Type"]`).
- `headers[name]` returns the values joined with `", "` for repeated names, as RFC 9110 allows; `headers.get_all(name)` returns every value as a `list[str]`, in received order.
- Iteration yields each distinct name once, in first-seen order, with received casing preserved for HTTP/1.1 (not promised on HTTP/2, per the product spec 2.13).
- Names are `str` (ASCII). Values are `str` decoded as latin-1, so decoding never fails.
- `Set-Cookie` is just another header here; no cookie handling.

## Library errors
Common base `HyperlyError(Exception)`. Each instance carries `category: str`, `host: str | None`, `message: str`. Messages never contain userinfo, path, query or header values (FR-009).

```text
HyperlyError
├── InvalidRequestError   malformed URL, unsupported scheme, bad argument; raised before any network activity
├── BodyTooLargeError     body exceeded max_body_size
└── TransportError        any failure while talking to the server
    ├── DnsError          name resolution failed
    ├── ConnectError      connection refused/unreachable/reset before a response
    └── TimeoutError      per-request time limit exceeded (also subclass of builtins.TimeoutError)
```
A server closing the connection mid-body, TLS certificate rejection and any other transport failure raise plain `TransportError` for now (TLS gets its own class in a later feature).

## Client / AsyncClient
Stateful handles, not data: each owns one engine instance (and its connection pool, bounded: 16 idle connections per host, 30 s idle timeout).

State machine: `open` → (`close()` or context exit) → `closed`. Calling `get` on a closed client raises `HyperlyError`. `close()` is idempotent. Not copyable across `fork` (child use raises `HyperlyError`).

## Request parameters (per call to `get`)
| Parameter | Type | Default | Validation |
|-----------|------|---------|------------|
| `url` | `str` | required | absolute `http`/`https` URL |
| `timeout` | `float` seconds | 30.0 | finite, > 0, else `InvalidRequestError` |
| `max_body_size` | `int` bytes | 67 108 864 (64 MiB) | ≥ 0, else `InvalidRequestError` |

## Build artifact (maintainer-facing)
One wheel per (platform, ABI variant) per D-3 in `research.md`, plus the pipeline run record (step name, pass/fail, duration). Retained as CI artifacts.

## Local test endpoint (test-only)
Scripted behaviours: fixed status/headers/body, delay before headers, silence after accept, body then abrupt close (truncation), large generated body, 302 with `Location`, duplicate and mixed-case headers, binary body.
