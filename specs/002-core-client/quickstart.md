# Quickstart: validating feature 002

## Prerequisites
As in `docs/pipeline.md`: Rust stable, Python 3.13+, `uv`, `cargo-deny`.

```bash
uv sync --group dev
uv run python scripts/pipeline.py      # lint, build, install the wheel, all tests
```

## End-to-end smoke check
Against any local JSON server on port 8000:

```python
import hyperly

with hyperly.Client(base_url="http://127.0.0.1:8000/api", headers={"Accept": "application/json"}) as c:
    created = c.post("items", json={"name": "a"})
    c.get("items", params={"tag": ["x", "y"], "active": True}).raise_for_status()
    c.patch(f"items/{created.data['id']}", json={"name": "b"})
    c.delete(f"items/{created.data['id']}")
```

## What proves each story

| Story | Check | Expected | Tests |
|---|---|---|---|
| 1 | every method and body kind against a recording server | method, URL, type and bytes match | `test_methods.py`, `test_bodies.py`, `test_urls.py` |
| 2 | merge and serialization tables | every row passes | `test_merge.py`, `test_query.py`, `test_headers_wire.py` |
| 3 | empty-body table; compressed bodies | values as in FR-018; damaged data raises | `test_response.py`, `test_a11_empty_bodies.py`, `test_compression.py` |
| 4 | one fixture per error class | the right class; no secrets in messages | `test_status.py`, `test_error_taxonomy.py` |
| 5 | server stalling at each phase (32 MiB body for send) | the matching timeout within 500 ms | `test_timeouts.py` |
| 6 | two local origins plus one HTTPS origin (Linux) | the other origin receives no credentials | `test_redirects.py`, `test_redirect_security.py` |
| 7 | 1 GiB stream, slow reader | under 32 MiB extra memory (plain, gzip) | `test_streaming.py`, `test_stream_memory.py` |
| 8 | count connections and in-progress requests | SC-007 and SC-008 | `test_pool.py`, `test_close.py`, `test_cleanup.py` |

Signatures: [contracts/python-api.md](contracts/python-api.md). Defaults: [data-model.md](data-model.md).
