# Parity matrix (walking skeleton)

Reference: Dio. Status values: `done`, `partial`, `none`.

| Feature | Hyperly equivalent | API status | Engine status | Test status | Known differences |
|---|---|---|---|---|---|
| GET | `Client.get`, `AsyncClient.get` | done | done | `tests/integration/test_sync_get.py`, `test_async_get.py` | no other methods yet; no query/header arguments |
| Response object | `Response(status_code, headers, content)` | done | done | `test_sync_get.py`, `test_empty_body.py` | `content` is raw bytes; no decoding, no `data` transform |
| Headers | `Headers` (case-insensitive, multi-value) | done | done | `tests/unit/test_headers.py` | values decoded as latin-1; HTTP/2 does not preserve name casing |
| Exceptions | `HyperlyError` tree | partial | done | `test_error_*.py`, `test_error_hierarchy.py` | no TLS/cancel/redirect/status classes yet. **Deliberate difference from Dio:** a non-2xx status returns a `Response` instead of raising |
| Body-size bound | `max_body_size` | done | done | `test_body_limit.py`, `test_memory_bound.py` | Dio has no built-in cap; default is 64 MiB |
