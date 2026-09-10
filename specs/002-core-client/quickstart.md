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

| Story | Check | Expected |
|---|---|---|
| 1 | every method and body kind against an echo server | method, URL, type and bytes match |
| 2 | merge and serialization tables | every row passes, sync and async |
| 3 | empty-body table; compressed bodies | values as in FR-018; corrupt data raises |
| 4 | one fixture per error class | the right class; no secrets in messages |
| 5 | server stalling at each phase (32 MiB body for send) | the matching timeout within 500 ms |
| 6 | two local origins plus one HTTPS origin | the other origin receives no credentials |
| 7 | 1 GiB stream, slow reader | under 32 MiB extra memory |
| 8 | count connections and in-progress requests | SC-007 and SC-008 |

Signatures: [contracts/python-api.md](contracts/python-api.md). Defaults: [data-model.md](data-model.md).
