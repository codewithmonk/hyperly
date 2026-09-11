# Contract: Python public API

Extends the [002 contract](../../002-core-client/contracts/python-api.md). Everything there is unchanged. This file lists the full set of public names, which the packaging test compares with `__all__`.

```python
__version__: str

class Headers: ...
class Request: ...
class Redirect: ...
class Response: ...
class Client: ...
class AsyncClient: ...

class CancelToken:
    def __init__(self) -> None: ...
    def cancel(self, reason: object = None) -> None: ...   # never blocks or raises
    @property
    def is_cancelled(self) -> bool: ...
    @property
    def reason(self) -> object: ...
    def raise_if_cancelled(self) -> None: ...              # the hook for interceptors (004)
    def wait(self, timeout: float | None = None) -> bool: ...  # blocks; True once cancelled
    async def wait_async(self) -> None: ...
```

Every request call of both clients (`request`, `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `stream`) accepts `cancel_token: CancelToken | None = None`.

`raise_if_cancelled()` raises `RequestCancelled` with no request, response or host.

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
├── RequestCancelled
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

## Private engine contract (`hyperly._native`)
```python
class Token:
    def cancel(self) -> None: ...
    def is_cancelled(self) -> bool: ...
    def wait(self, timeout: float | None) -> bool: ...     # releases the lock, notices Ctrl-C
    def wait_async(self) -> Awaitable[None]: ...

# Engine.send_blocking / send_async take one more argument, `token: Token | None`.
# ResponseHandle keeps it, so reads need no extra argument.
```
