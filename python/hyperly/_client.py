from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable, Collection, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from types import TracebackType
from typing import NamedTuple, Self, TypedDict, Unpack
from urllib.parse import urlsplit, urlunsplit

from hyperly import _config, _native
from hyperly._build import HeaderInput, add_query, build_url, encode_body
from hyperly._cancel import CancelToken, cancelled_error
from hyperly._config import UNSET, Settings, StatusRule, Unset, invalid
from hyperly._models import (
    BodyStream,
    Headers,
    Redirect,
    Request,
    Response,
    status_error,
)

_TIMEOUTS = ("timeout", "connect_timeout", "send_timeout", "receive_timeout")


def _limits(settings: Settings, options: RequestOptions, kind: str) -> _Limits:
    """(total, connect, send, receive): request, then client, then the default."""
    resolved: list[float | None] = []
    defaults = _config.STREAM_LIMITS if kind == "stream" else _config.BUFFERED_LIMITS
    for name, default in zip(_TIMEOUTS, defaults, strict=True):
        value = _config.timeout(options.get(name, getattr(settings, name)), name)
        resolved.append(default if value is UNSET else value)
    total, connect, send, receive = resolved
    return total, connect, send, receive


class RequestOptions(TypedDict, total=False):
    headers: HeaderInput | None
    params: Mapping[str, object] | None
    list_style: str
    sensitive_headers: Collection[str]
    content: bytes | None
    text: str | None
    json: object
    data: Mapping[str, object] | None
    timeout: float | None
    connect_timeout: float | None
    send_timeout: float | None
    receive_timeout: float | None
    max_body_size: int | None
    response_type: str
    validate_status: StatusRule | None
    receive_error_body: bool
    follow_redirects: bool
    max_redirects: int
    allow_https_downgrade: bool
    allow_cross_origin_auth: bool
    cancel_token: CancelToken | None


type _Headers = list[tuple[str, bytes]]
type _Limits = tuple[float | None, float | None, float | None, float | None]
type _Redirects = tuple[bool, int, bool, bool, list[str]]
type _Send = tuple[str, str, _Headers, _Headers, str | None, bytes | None, _Limits, _Redirects]


class _Call(NamedTuple):
    send: _Send  # the engine's arguments
    limit: int | None
    kind: str
    rule: StatusRule | None
    error_body: bool
    token: CancelToken | None


def _prepare(settings: Settings, method: object, url: object, options: RequestOptions) -> _Call:
    """Raises before any network activity."""
    unknown = options.keys() - RequestOptions.__annotations__.keys()
    if unknown:
        raise TypeError(f"unexpected keyword argument {min(unknown)!r}")
    if not isinstance(method, str):
        raise invalid("method must be a str")
    style = _config.list_style(options.get("list_style", settings.list_style))
    full = add_query(build_url(settings.base_url, url), settings.params, options.get("params"), style)
    kind = _config.response_type(options.get("response_type", settings.response_type))
    limits = _limits(settings, options, kind)
    limit = _config.max_body_size(options.get("max_body_size", settings.max_body_size))
    if limit is UNSET:  # the default cap is for buffered bodies only
        limit = None if kind == "stream" else _config.DEFAULT_MAX_BODY_SIZE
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
    error_body = _config.flag(options.get("receive_error_body", settings.receive_error_body), "receive_error_body")
    redirects = (
        _config.flag(options.get("follow_redirects", settings.follow_redirects), "follow_redirects"),
        _config.max_redirects(options.get("max_redirects", settings.max_redirects)),
        _config.flag(
            options.get("allow_https_downgrade", settings.allow_https_downgrade), "allow_https_downgrade"
        ),
        _config.flag(
            options.get("allow_cross_origin_auth", settings.allow_cross_origin_auth), "allow_cross_origin_auth"
        ),
        sorted(sensitive),
    )
    token = options.get("cancel_token")
    if token is not None and not isinstance(token, CancelToken):
        raise invalid("cancel_token must be a CancelToken or None")
    send = (method, full, headers, scoped, settings.base_url, body, limits, redirects)
    call = _Call(send, limit, kind, rule, error_body, token)
    if token is not None and token.is_cancelled:  # FR-005: before any network activity
        raise cancelled_error(token, _unsent(call), urlsplit(full).hostname)
    return call


def _settings(*args: object) -> Settings:
    settings = _config.settings(*args)
    add_query("", settings.params, None, settings.list_style)  # reject bad client params now, not per request
    return settings


def _unsent(call: _Call) -> Request | None:
    """The request as built, for errors raised before there is a response."""
    method, url, headers, _, _, body, _, _ = call.send
    try:
        parts = urlsplit(url)
    except ValueError:  # a URL too broken to describe; the engine's error stands alone
        return None
    clean = parts._replace(netloc=parts.netloc.rpartition("@")[2])
    return Request(method, urlunsplit(clean), Headers((n, v.decode("latin-1")) for n, v in headers), body)


def _sent(handle: _native.ResponseHandle, call: _Call) -> Request:
    return Request(handle.method, handle.request_url, Headers(handle.sent_headers), call.send[5])


# Test-only: runs just before each final check so a test can cancel on either side of it.
_before_final_check: Callable[[], None] | None = None


def _cancelled_with_head(call: _Call, handle: _native.ResponseHandle, started: float) -> _native.RequestCancelled:
    """The final response's head had arrived, so the error carries it, without a body or history (FR-011)."""
    assert call.token is not None
    e = cancelled_error(call.token, _sent(handle, call), urlsplit(call.send[1]).hostname)
    e.response = _response(handle, call, b"", started, bare=True)
    return e


def _stop_if_cancelled(call: _Call, handle: _native.ResponseHandle, started: float) -> None:
    """The linearisation point (FR-014); the order of outcomes is in data-model.md, "Outcome precedence"."""
    if _before_final_check is not None:
        _before_final_check()
    if call.token is not None and call.token.is_cancelled:
        raise _cancelled_with_head(call, handle, started)


def _engine_error(call: _Call, e: _native.HyperlyError) -> None:
    """Common to both clients: a cancelled token beats every failure except a time limit seen to pass."""
    if call.token is not None and (
        isinstance(e, _native.RequestCancelled)
        or (call.token.is_cancelled and not isinstance(e, _native.TimeoutError))
    ):
        raise cancelled_error(call.token, _unsent(call), urlsplit(call.send[1]).hostname) from None
    e.request = _unsent(call)
    if e.history:  # plain tuples from the engine
        e.history = tuple(Redirect(*hop) for hop in e.history)  # type: ignore[misc]


def _response(
    handle: _native.ResponseHandle,
    call: _Call,
    content: bytes | None,
    started: float,
    is_async: bool = False,
    bare: bool = False,
) -> Response:
    """`bare`: the head only, as carried by `RequestCancelled`: no redirect history."""
    request = _sent(handle, call)
    stream = None
    if content is None:
        token, host = call.token, urlsplit(call.send[1]).hostname
        cancelled = (lambda: cancelled_error(token, request, host)) if token is not None else None
        stream = BodyStream(handle, call.limit, request, is_async, cancelled)
    return Response(
        handle.status,
        handle.reason,
        Headers(handle.headers),
        content,
        handle.url,
        timedelta(seconds=time.perf_counter() - started),
        request,
        history=() if bare else tuple(Redirect(*hop) for hop in handle.history),
        _response_type=call.kind if call.kind != "stream" or stream else "json",
        _status_rule=call.rule,
        _stream=stream,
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
        max_body_size: int | None | Unset = UNSET,
        validate_status: StatusRule | None = None,
        receive_error_body: bool = True,
        timeout: float | None | Unset = UNSET,
        connect_timeout: float | None | Unset = UNSET,
        send_timeout: float | None | Unset = UNSET,
        receive_timeout: float | None | Unset = UNSET,
        follow_redirects: bool = True,
        max_redirects: int = 5,
        allow_https_downgrade: bool = False,
        allow_cross_origin_auth: bool = False,
        max_requests: int = 100,
        max_idle_per_host: int = 16,
        idle_timeout: float | None = 30.0,
        reuse_connections: bool = True,
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size,
            validate_status, receive_error_body, timeout, connect_timeout, send_timeout, receive_timeout,
            follow_redirects, max_redirects, allow_https_downgrade, allow_cross_origin_auth,
        )
        self._engine = _native.Engine(*_config.pool(max_requests, max_idle_per_host, idle_timeout, reuse_connections))

    def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        call = _prepare(self._settings, method, url, options)
        try:
            handle = self._engine.send_blocking(*call.send, call.token._native if call.token else None)
        except _native.HyperlyError as e:
            _engine_error(call, e)
            raise
        keep_open = False
        try:
            _stop_if_cancelled(call, handle, started)
            rejected = call.rule is not None and not call.rule(handle.status)
            _stop_if_cancelled(call, handle, started)
            if call.kind == "stream" and not rejected:
                keep_open = True  # the response owns the handle now
                return _response(handle, call, None, started, is_async=False)
            content = b""
            if not rejected or call.error_body:
                try:
                    # a rejected stream's error body gets the buffered cap
                    cap = call.limit if call.kind != "stream" or call.limit is not None else _config.DEFAULT_MAX_BODY_SIZE
                    content = handle.read_all(cap)
                except _UNREADABLE:
                    if not rejected:
                        raise
            response = _response(handle, call, content, started)
            _stop_if_cancelled(call, handle, started)  # the last look: a call has returned once this has run (FR-014)
            if rejected:
                raise status_error(response)
            return response
        except _native.HyperlyError as e:
            if call.token is not None and isinstance(e, _native.RequestCancelled):
                raise _cancelled_with_head(call, handle, started) from None
            if e.request is None:
                e.request = _sent(handle, call)
            raise
        finally:
            if not keep_open:
                handle.close()

    @contextmanager
    def stream(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Iterator[Response]:
        """A response whose body is read inside the block; leaving it releases the connection."""
        options["response_type"] = "stream"
        response = self.request(method, url, **options)
        try:
            yield response
        finally:
            response.close()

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
        max_body_size: int | None | Unset = UNSET,
        validate_status: StatusRule | None = None,
        receive_error_body: bool = True,
        timeout: float | None | Unset = UNSET,
        connect_timeout: float | None | Unset = UNSET,
        send_timeout: float | None | Unset = UNSET,
        receive_timeout: float | None | Unset = UNSET,
        follow_redirects: bool = True,
        max_redirects: int = 5,
        allow_https_downgrade: bool = False,
        allow_cross_origin_auth: bool = False,
        max_requests: int = 100,
        max_idle_per_host: int = 16,
        idle_timeout: float | None = 30.0,
        reuse_connections: bool = True,
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size,
            validate_status, receive_error_body, timeout, connect_timeout, send_timeout, receive_timeout,
            follow_redirects, max_redirects, allow_https_downgrade, allow_cross_origin_auth,
        )
        self._engine = _native.Engine(*_config.pool(max_requests, max_idle_per_host, idle_timeout, reuse_connections))

    async def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        call = _prepare(self._settings, method, url, options)
        try:
            handle = await self._engine.send_async(*call.send, call.token._native if call.token else None)
        except _native.HyperlyError as e:
            _engine_error(call, e)
            raise
        keep_open = False
        try:
            _stop_if_cancelled(call, handle, started)
            rejected = call.rule is not None and not call.rule(handle.status)
            _stop_if_cancelled(call, handle, started)
            if call.kind == "stream" and not rejected:
                keep_open = True  # the response owns the handle now
                return _response(handle, call, None, started, is_async=True)
            content = b""
            if not rejected or call.error_body:
                try:
                    # a rejected stream's error body gets the buffered cap
                    cap = call.limit if call.kind != "stream" or call.limit is not None else _config.DEFAULT_MAX_BODY_SIZE
                    content = await handle.read_all_async(cap)
                except _UNREADABLE:
                    if not rejected:
                        raise
            response = _response(handle, call, content, started)
            _stop_if_cancelled(call, handle, started)  # the last look: a call has returned once this has run (FR-014)
            if rejected:
                raise status_error(response)
            return response
        except _native.HyperlyError as e:
            if call.token is not None and isinstance(e, _native.RequestCancelled):
                raise _cancelled_with_head(call, handle, started) from None
            if e.request is None:
                e.request = _sent(handle, call)
            raise
        finally:
            if not keep_open:
                handle.close()

    @asynccontextmanager
    async def stream(self, method: str, url: str, **options: Unpack[RequestOptions]) -> AsyncIterator[Response]:
        """A response whose body is read inside the block; leaving it releases the connection."""
        options["response_type"] = "stream"
        response = await self.request(method, url, **options)
        try:
            yield response
        finally:
            await response.aclose()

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
