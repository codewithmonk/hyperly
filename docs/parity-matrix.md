# Parity matrix

Reference: Dio. Status values: `done`, `partial`, `none`.

| Feature | Hyperly equivalent | API status | Engine status | Test status | Known differences |
|---|---|---|---|---|---|
| Request methods | `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `request` | done | done | `tests/integration/test_methods.py` | `request` takes the method name first |
| Base URL | `Client(base_url=)` | done | done | `tests/unit/test_urls.py` | a `//host` URL names another host |
| Request bodies | `content=`, `text=`, `json=`, `data=` | partial | done | `tests/integration/test_bodies.py` | four arguments instead of one `data` object; no multipart |
| Default and per-request headers | `headers=` | done | done | `tests/unit/test_merge.py`, `tests/integration/test_headers_wire.py` | client credential headers stay on the base URL's origin |
| Query parameters | `params=`, `list_style=` | done | done | `tests/unit/test_query.py` | three list styles, no custom encoder yet; spaces become `+` |
| Base options | `Client(...)` keyword arguments | done | done | `tests/unit/test_merge.py` | |
| Timeouts | `timeout=`, `connect_timeout=`, `send_timeout=`, `receive_timeout=` | done | done | `tests/integration/test_timeouts.py` | adds a total deadline; the send limit cannot see buffered data |
| Redirects | `follow_redirects=`, `max_redirects=`, `response.history` | done | done | `tests/integration/test_redirects.py`, `test_redirect_security.py` | credentials never cross origins and https to http is refused unless allowed; 307/308 resend the body |
| Connection pool and close | `max_requests=`, `max_idle_per_host=`, `idle_timeout=`, `reuse_connections=`, `close()` | done | done | `tests/integration/test_pool.py`, `test_close.py` | the cap counts requests, not sockets |
| Response object | `Response`, `Request` | partial | done | `tests/integration/test_response.py`, `test_a11_empty_bodies.py` | no `extra` or cookies |
| Response types | `response_type=` json, text, bytes, stream | done | done | `test_response.py` | a bad JSON body fails when read, not at request time |
| Streaming | `client.stream()`, `iter_bytes`, `iter_text`, `iter_lines` | done | done | `tests/integration/test_streaming.py`, `test_stream_memory.py` | no size cap or total deadline by default |
| Compression | automatic gzip, deflate, br, zstd | done | done | `test_compression.py` | limit applies to decompressed bytes |
| Headers | `Headers` (case-insensitive, multi-value) | done | done | `tests/unit/test_headers.py` | values decoded as latin-1; HTTP/2 does not preserve name casing |
| Status validation | `validate_status=`, `raise_for_status()` | done | done | `tests/integration/test_status.py` | **Deliberate difference from Dio:** every status returns a `Response` unless a rule says otherwise |
| `receiveDataWhenStatusError` | `receive_error_body=` | done | done | `test_status.py` | default on, within the body limit |
| Exceptions | `HyperlyError` tree | partial | done | `test_error_taxonomy.py`, `test_error_*.py` | `RequestCancelled` for a cancel |
| Body-size bound | `max_body_size` | done | done | `test_body_limit.py`, `test_memory_bound.py` | Dio has no built-in cap; default is 64 MiB |
| Cancellation | `CancelToken`, `cancel_token=`, `RequestCancelled` | done | done | `tests/integration/test_cancel_*.py` | one token for many requests; reason is any object, never in the message; no callbacks (wait on the token); a cancelled token stays cancelled; a stalled upload's connection stays open until the operating system gives up (about 30 s on Linux, unbounded on macOS and Windows) |
| Cancelling a stalled upload's socket | none yet | none | none | `test_cancel_leaks.py` (call, slot and memory only) | follow-up feature `specs/004-stalled-upload-socket`; needs control of the socket, which reqwest does not expose |
