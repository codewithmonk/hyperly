# Contract: Python public API

Extends the [001 contract](../../001-walking-skeleton/contracts/python-api.md). Field meanings and defaults are in [data-model.md](../data-model.md). `AsyncClient` has the same signatures with `async` methods.

```python
__version__: str

class Headers(Mapping[str, str]): ...   # as in 001
class Request:      # method, url, headers, content
    ...
class Redirect:     # status_code, url, location
    ...
class AsyncClient:  # Client's signatures, awaited; aclose()
    ...

class Client:
    def __init__(self, *, base_url=..., headers=..., params=..., list_style=...,
                 timeout=..., connect_timeout=..., send_timeout=..., receive_timeout=...,
                 follow_redirects=..., max_redirects=..., allow_https_downgrade=...,
                 allow_cross_origin_auth=..., sensitive_headers=...,
                 validate_status=..., receive_error_body=..., response_type=...,
                 max_body_size=..., max_requests=..., max_idle_per_host=...,
                 idle_timeout=..., reuse_connections=...) -> None: ...

    def request(self, method: str, url: str, *, content: bytes = ..., text: str = ...,
                json: object = ..., data: Mapping[str, object] = ...,
                # plus every setting marked "per request"
                ) -> Response: ...

    def get(self, url, **kw) -> Response: ...       # likewise post, put, patch,
    def stream(self, method, url, **kw) -> ContextManager[Response]: ...  # delete, head, options
    def close(self) -> None: ...

class Response:
    status_code: int
    reason_phrase: str
    headers: Headers
    url: str
    elapsed: datetime.timedelta
    request: Request
    history: tuple[Redirect, ...]
    encoding: str
    content: bytes
    text: str
    data: object
    def json(self) -> object: ...
    def raise_for_status(self) -> None: ...
    def iter_bytes(self) -> Iterator[bytes]: ...    # aiter_bytes on async responses
    def iter_text(self) -> Iterator[str]: ...       # aiter_text
    def iter_lines(self) -> Iterator[str]: ...      # aiter_lines
    def close(self) -> None: ...                    # aclose
```

`stream(...)` is `request(..., response_type="stream")` that closes on exit. A response obtained from `request` with that type must be closed by the caller.

## Exceptions
```text
HyperlyError
├── InvalidRequestError
│   └── EncodingError
├── BodyTooLargeError
├── DecodingError
├── StatusError
├── RedirectError
├── StreamError
├── ClientClosedError
└── TransportError
    ├── DnsError
    ├── ConnectError
    │   └── TlsError
    └── TimeoutError            (also builtins.TimeoutError)
        ├── ConnectTimeout
        ├── SendTimeout
        ├── ReceiveTimeout
        └── DeadlineExceeded
```

## Compatibility with 001
`get(url, timeout=, max_body_size=)`, `Response.status_code/headers/content`, `Headers` and every 001 exception keep working. Behaviour changes: redirects are followed; compressed bodies are decoded, and `Content-Encoding` and `Content-Length` are then absent from the headers.

## Private engine contract (`hyperly._native`)
```python
class Engine:
    def __init__(self, max_requests: int, max_idle_per_host: int, idle_timeout: float | None) -> None: ...
    def send_blocking(self, method, url, headers: list[tuple[str, bytes]], scoped_headers, scope_url,
                      body: bytes | None, limits: tuple[float | None, ...], redirects: tuple) -> ResponseHandle: ...
    def send_async(...) -> Awaitable[ResponseHandle]: ...
    def close(self) -> None: ...

class ResponseHandle:   # status, reason, headers, url, method, sent_headers, history
    def read_all(self, max_size: int | None) -> bytes: ...    # and read_all_async
    def read_chunk(self, max_total: int | None) -> bytes | None: ...  # and read_chunk_async
    def close(self) -> None: ...
```
