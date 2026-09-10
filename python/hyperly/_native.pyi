import builtins
from collections.abc import Awaitable

from hyperly._models import Request, Response

__version__: str

class HyperlyError(Exception):
    category: str
    host: str | None
    message: str
    request: Request | None
    response: Response | None

class InvalidRequestError(HyperlyError): ...
class BodyTooLargeError(HyperlyError): ...
class DecodingError(HyperlyError): ...
class EncodingError(InvalidRequestError): ...
class TransportError(HyperlyError): ...
class DnsError(TransportError): ...
class ConnectError(TransportError): ...
class TlsError(ConnectError): ...
class StatusError(HyperlyError): ...
class TimeoutError(TransportError, builtins.TimeoutError): ...

class ResponseHandle:
    status: int
    headers: list[tuple[str, str]]
    url: str
    reason: str
    method: str
    sent_headers: list[tuple[str, str]]
    def read_all(self, max_size: int | None) -> bytes: ...
    def read_all_async(self, max_size: int | None) -> Awaitable[bytes]: ...
    def close(self) -> None: ...

class Engine:
    def __init__(self) -> None: ...
    def send_blocking(
        self,
        method: str,
        url: str,
        headers: list[tuple[str, bytes]],
        scoped_headers: list[tuple[str, bytes]],
        scope_url: str | None,
        body: bytes | None,
        timeout: float | None,
    ) -> ResponseHandle: ...
    def send_async(
        self,
        method: str,
        url: str,
        headers: list[tuple[str, bytes]],
        scoped_headers: list[tuple[str, bytes]],
        scope_url: str | None,
        body: bytes | None,
        timeout: float | None,
    ) -> Awaitable[ResponseHandle]: ...
    def close(self) -> None: ...
