# Quickstart: validating cancellation

Setup as in [002's quickstart](../002-core-client/quickstart.md): `uv sync --group dev`, `uv run maturin develop`. Full gate: `uv run python scripts/pipeline.py`.

```python
import threading
import hyperly

token = hyperly.CancelToken()
threading.Timer(0.5, token.cancel, ["took too long for the user"]).start()
try:
    hyperly.Client().get("http://127.0.0.1:8000/slow", cancel_token=token)
except hyperly.RequestCancelled as e:
    print(e.reason)
```

| Story | Run | Expect |
|---|---|---|
| 1 token basics | `uv run pytest tests/integration/test_cancel_token.py` | pre-cancelled calls reach no server |
| 2, 3 in flight | `uv run pytest tests/integration/test_cancel_phases.py tests/integration/test_cancel_sync.py` | every phase ends within 100 ms; Ctrl-C raises |
| 4 errors | `uv run pytest tests/integration/test_cancel_errors.py` | cancel, timeouts and failures stay distinct |
| 5 shared | `uv run pytest tests/integration/test_cancel_shared.py` | one cancel ends 100 requests |
| 6 body | `uv run pytest tests/integration/test_cancel_body.py` | connection dropped, next request uses a new one |
| 7 races | `uv run pytest tests/integration/test_cancel_race.py` | one allowed outcome per call, no hang |
| 8 hygiene | `uv run pytest tests/integration/test_cancel_leaks.py` | descriptors, sockets, threads and tasks back to baseline |

Rules and outcomes: [data-model.md](data-model.md). API: [contracts/python-api.md](contracts/python-api.md).
