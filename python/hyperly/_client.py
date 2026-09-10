from __future__ import annotations

import math
import time
from collections.abc import Collection, Mapping
from datetime import timedelta
from types import TracebackType
from typing import Self, TypedDict, Unpack

from hyperly import _config, _native
from hyperly._build import HeaderInput, add_query, build_url, encode_body
from hyperly._config import UNSET, Settings, invalid
from hyperly._models import Headers, Request, Response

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


type _Headers = list[tuple[str, bytes]]
type _Send = tuple[str, str, _Headers, _Headers, str | None, bytes | None, float]
type _Prepared = tuple[_Send, int | None, str]  # engine arguments, body limit, response type


def _prepare(settings: Settings, method: object, url: object, options: RequestOptions) -> _Prepared:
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
    return (method, full, headers, scoped, settings.base_url, body, timeout), limit, kind


def _settings(*args: object) -> Settings:
    settings = _config.settings(*args)
    add_query("", settings.params, None, settings.list_style)  # reject bad client params now, not per request
    return settings


def _response(
    handle: _native.ResponseHandle, content: bytes, kind: str, sent: bytes | None, started: float
) -> Response:
    return Response(
        handle.status,
        handle.reason,
        Headers(handle.headers),
        content,
        handle.url,
        timedelta(seconds=time.perf_counter() - started),
        Request(handle.method, handle.url, Headers(handle.sent_headers), sent),
        response_type=kind,
    )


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
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size
        )
        self._engine = _native.Engine()

    def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        args, limit, kind = _prepare(self._settings, method, url, options)
        handle = self._engine.send_blocking(*args)
        try:
            return _response(handle, handle.read_all(limit), kind, args[5], started)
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
    ) -> None:
        self._settings = _settings(
            base_url, headers, params, list_style, sensitive_headers, response_type, max_body_size
        )
        self._engine = _native.Engine()

    async def request(self, method: str, url: str, **options: Unpack[RequestOptions]) -> Response:
        started = time.perf_counter()
        args, limit, kind = _prepare(self._settings, method, url, options)
        handle = await self._engine.send_async(*args)
        try:
            return _response(handle, await handle.read_all_async(limit), kind, args[5], started)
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
