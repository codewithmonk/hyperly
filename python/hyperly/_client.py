from __future__ import annotations

import math
import time
from collections.abc import Collection, Mapping
from datetime import timedelta
from types import TracebackType
from typing import NamedTuple, Self, TypedDict, Unpack
from urllib.parse import urlsplit, urlunsplit

from hyperly import _config, _native
from hyperly._build import HeaderInput, add_query, build_url, encode_body
from hyperly._config import UNSET, Settings, StatusRule, invalid
from hyperly._models import Headers, Request, Response, status_error

DEFAULT_TIMEOUT = 30.0


MAX_TIMEOUT = 365 * 24 * 3600.0  # one year; larger values are almost certainly mistakes


def _timeout(timeout: float) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        raise invalid("timeout must be a number")
    try:
        finite = math.isfinite(timeout)  # OverflowError for an int too large for a float
    except OverflowError:
        finite = False
    if not finite or not 0 < timeout <= MAX_TIMEOUT:
        raise invalid(f"timeout must be greater than 0 and at most {MAX_TIMEOUT:g} seconds")
    return float(timeout)


class RequestOptions(TypedDict, total=False):
    headers: HeaderInput | None
    params: Mapping[str, object] | None
    list_style: str
    sensitive_headers: Collection[str]
    content: bytes | None
    text: str | None
    json: object
    data: Mapping[str, object] | None
    timeout: float
    max_body_size: int | None
    response_type: str
    validate_status: StatusRule | None
    receive_error_body: bool


type _Headers = list[tuple[str, bytes]]
type _Send = tuple[str, str, _Headers, _Headers, str | None, bytes | None, float]


class _Call(NamedTuple):
    send: _Send  # the engine's arguments
    limit: int | None
    kind: str
    rule: StatusRule | None
    error_body: bool


def _prepare(settings: Settings, method: object, url: object, options: RequestOptions) -> _Call:
    """Raises before any network activity."""
    unknown = options.keys() - RequestOptions.__annotations__.keys()
    if unknown:
        raise TypeError(f"unexpected keyword argument {min(unknown)!r}")
    if not isinstance(method, str):
        raise invalid("method must be a str")
    style = _config.list_style(options.get("list_style", settings.list_style))
    full = add_query(build_url(settings.base_url, url), settings.params, options.get("params"), style)
    timeout = _timeout(options.get("timeout", DEFAULT_TIMEOUT))
    limit = _config.max_body_size(options.get("max_body_size", settings.max_body_size))
    kind = _config.response_type(options.get("response_type", settings.response_type))
    body, content_type = encode_body(
        options.get("content"), options.get("text"), options.get("json", UNSET), options.get("data"), style
    )
    sensitive = settings.sensitive | _config.sensitive_headers(options.get("sensitive_headers", ()))
    headers, scoped = _config.merge_headers(
        settings.headers, _config.header_items(options.get("headers")), sensitive
    )
    if content_type is not None and not any(n.lower() == "content-type" for n, _ in headers + scoped):
        headers.append(("content-type", content_type.encode()))
    rule = _config.validate_status(options.get("validate_status", settings.validate_status))
    error_body = _config.receive_error_body(options.get("receive_error_body", settings.receive_error_body))
    send = (method, full, headers, scoped, settings.base_url, body, timeout)
    return _Call(send, limit, kind, rule, error_body)


def _settings(*args: object) -> Settings:
    settings = _config.settings(*args)
    add_query("", settings.params, None, settings.list_style)  # reject bad client params now, not per request
    return settings


def _unsent(call: _Call) -> Request | None:
    """The request as built, for errors raised before there is a response."""
    method, url, headers, _, _, body, _ = call.send
    try:
        parts = urlsplit(url)
    except ValueError:  # a URL too broken to describe; the engine's error stands alone
        return None
    clean = parts._replace(netloc=parts.netloc.rpartition("@")[2])
    return Request(method, urlunsplit(clean), Headers((n, v.decode("latin-1")) for n, v in headers), body)


def _sent(handle: _native.ResponseHandle, call: _Call) -> Request:
    return Request(handle.method, handle.url, Headers(handle.sent_headers), call.send[5])


def _response(handle: _native.ResponseHandle, call: _Call, content: bytes, started: float) -> Response:
    return Response(
        handle.status,
        handle.reason,
        Headers(handle.headers),
        content,
        handle.url,
        timedelta(seconds=time.perf_counter() - started),
        _sent(handle, call),
        response_type=call.kind,
        status_rule=call.rule,
    )


# An error body that cannot be had does not hide the status error.
_UNREADABLE = (_native.BodyTooLargeError, _native.DecodingError)


class Client:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        headers: HeaderInput | None = None,
        params: Mapping[str, object] | None = None,
        list_style: str = "repeat",
        sensitive_headers: Collection[str] = (),
        response_type: str = "json",
        max_body_size: int | None = _config.DEFAULT_MAX_BODY_SIZE,
        validate_status: StatusRule | None = None,
        receive_error_body: bool = True,
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size,
            validate_status, receive_error_body,
        )
        self._engine = _native.Engine()

    def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        call = _prepare(self._settings, method, url, options)
        try:
            handle = self._engine.send_blocking(*call.send)
        except _native.HyperlyError as e:
            e.request = _unsent(call)
            raise
        try:
            rejected = call.rule is not None and not call.rule(handle.status)
            content = b""
            if not rejected or call.error_body:
                try:
                    content = handle.read_all(call.limit)
                except _UNREADABLE:
                    if not rejected:
                        raise
            response = _response(handle, call, content, started)
            if rejected:
                raise status_error(response)
            return response
        except _native.HyperlyError as e:
            if e.request is None:
                e.request = _sent(handle, call)
            raise
        finally:
            handle.close()

    def get(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("GET", url, **options)

    def post(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("POST", url, **options)

    def put(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("PUT", url, **options)

    def patch(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("PATCH", url, **options)

    def delete(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("DELETE", url, **options)

    def head(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("HEAD", url, **options)

    def options(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return self.request("OPTIONS", url, **options)

    def close(self) -> None:
        self._engine.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AsyncClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        headers: HeaderInput | None = None,
        params: Mapping[str, object] | None = None,
        list_style: str = "repeat",
        sensitive_headers: Collection[str] = (),
        response_type: str = "json",
        max_body_size: int | None = _config.DEFAULT_MAX_BODY_SIZE,
        validate_status: StatusRule | None = None,
        receive_error_body: bool = True,
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size,
            validate_status, receive_error_body,
        )
        self._engine = _native.Engine()

    async def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        call = _prepare(self._settings, method, url, options)
        try:
            handle = await self._engine.send_async(*call.send)
        except _native.HyperlyError as e:
            e.request = _unsent(call)
            raise
        try:
            rejected = call.rule is not None and not call.rule(handle.status)
            content = b""
            if not rejected or call.error_body:
                try:
                    content = await handle.read_all_async(call.limit)
                except _UNREADABLE:
                    if not rejected:
                        raise
            response = _response(handle, call, content, started)
            if rejected:
                raise status_error(response)
            return response
        except _native.HyperlyError as e:
            if e.request is None:
                e.request = _sent(handle, call)
            raise
        finally:
            handle.close()

    async def get(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("GET", url, **options)

    async def post(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("POST", url, **options)

    async def put(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("PUT", url, **options)

    async def patch(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("PATCH", url, **options)

    async def delete(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("DELETE", url, **options)

    async def head(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("HEAD", url, **options)

    async def options(self, url: str, **options: Unpack[RequestOptions]) -> Response:
        return await self.request("OPTIONS", url, **options)

    async def aclose(self) -> None:
        self._engine.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()
