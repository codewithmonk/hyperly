# Parity matrix

Reference: Dio. Status values: `done`, `partial`, `none`.

| Feature | Hyperly equivalent | API status | Engine status | Test status | Known differences |
|---|---|---|---|---|---|
| Request methods | `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `request` | done | done | `tests/integration/test_methods.py` | `request` takes the method name first |
| Base URL | `Client(base_url=)` | done | done | `tests/unit/test_urls.py` | a `//host` URL names another host |
| Request bodies | `content=`, `text=`, `json=`, `data=` | partial | done | `tests/integration/test_bodies.py` | four arguments instead of one `data` object; no multipart |
| Default and per-request headers | `headers=` | done | done | `tests/unit/test_merge.py`, `tests/integration/test_headers_wire.py` | client credential headers stay on the base URL's origin |
| Query parameters | `params=`, `list_style=` | done | done | `tests/unit/test_query.py` | three list styles, no custom encoder yet; spaces become `+` |
| Base options | `Client(...)` keyword arguments | partial | done | `tests/unit/test_merge.py` | timeouts, redirects, status rule and pool settings still to come |
| Response object | `Response`, `Request` | partial | done | `tests/integration/test_response.py`, `test_a11_empty_bodies.py` | `history` and `raise_for_status` still to come; no `extra` or cookies |
| Response types | `response_type=` json, text, bytes | partial | done | `test_response.py` | no stream type yet; a bad JSON body fails when read, not at request time |
| Compression | automatic gzip, deflate, br, zstd | done | done | `test_compression.py` | limit applies to decompressed bytes |
| Headers | `Headers` (case-insensitive, multi-value) | done | done | `tests/unit/test_headers.py` | values decoded as latin-1; HTTP/2 does not preserve name casing |
| Exceptions | `HyperlyError` tree | partial | done | `test_error_*.py`, `test_error_hierarchy.py` | no TLS/cancel/redirect/status classes yet. **Deliberate difference from Dio:** a non-2xx status returns a `Response` instead of raising |
| Body-size bound | `max_body_size` | done | done | `test_body_limit.py`, `test_memory_bound.py` | Dio has no built-in cap; default is 64 MiB |
