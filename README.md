# Hyperly

A Rust-powered HTTP client for Python (3.13 and later, including free-threaded builds). It has the same API for
synchronous code (`Client`) and asyncio (`AsyncClient`), and aims for functional parity with Flutter's Dio.

Not for untrusted URLs yet: SSRF protection is a later feature.

## Use

```python
import threading

import hyperly

client = hyperly.Client(base_url="https://api.example.com")
response = client.get("users", params={"page": 1})
print(response.status_code, response.text)
```

```python
async with hyperly.AsyncClient() as client:
    response = await client.post("https://api.example.com/items", json={"name": "x"})
```

Bodies, query parameters, headers, redirects, time limits, response streaming and the error tree are described in
[docs/client.md](docs/client.md).

## Cancel a request

A `CancelToken` stops every request it is passed to, in any phase (waiting for a slot, name lookup, connect, TLS,
sending, waiting for headers, redirects, reading the body), from any thread, with no sockets, tasks or pool slots
left behind.

```python
token = hyperly.CancelToken()
threading.Timer(2, token.cancel, args=("user left",)).start()
try:
    client.get(url, cancel_token=token)
except hyperly.RequestCancelled as e:
    print(e.reason)  # "user left"
```

- One token can govern many requests, on many clients, threads and event loops. `cancel()` never blocks and is
  idempotent; a cancelled token stays cancelled.
- Cancelling the asyncio task is different from cancelling the token: the task raises `asyncio.CancelledError` and
  the token stays live.
- A cancel is never reported as a timeout, and a timeout is never reported as a cancel.
- What cancellation cannot undo (the socket of a stalled upload on some systems, a name lookup already running,
  data already delivered) and how it differs from Dio are in the Cancellation section of
  [docs/client.md](docs/client.md).

## Build from source

```bash
uv sync --group dev
uv run maturin develop
```

The full lint, build and test run, with the platform prerequisites, is in [docs/pipeline.md](docs/pipeline.md).
`PIPELINE_PYTHON=3.14t` builds and tests the free-threaded build.

## More

- [docs/parity-matrix.md](docs/parity-matrix.md): what is done against Dio, feature by feature.
- [docs/hyperly-product-spec.md](docs/hyperly-product-spec.md): the product specification.
- `specs/`: one folder per feature (spec, plan, research, tasks).
