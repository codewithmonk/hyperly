from __future__ import annotations

import math
from types import TracebackType
from typing import Self

from hyperly import _native
from hyperly._models import Headers, Response

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_BODY_SIZE = 64 * 1024 * 1024


MAX_TIMEOUT = 365 * 24 * 3600.0  # one year; larger values are almost certainly mistakes
_U64_MAX = 2**64 - 1


def _invalid(detail: str) -> _native.InvalidRequestError:
    """Same shape as the Rust-raised errors: category, host, message."""
    message = f"invalid_request error: {detail}"
    e = _native.InvalidRequestError(message)
    e.category, e.host, e.message = "invalid_request", None, message
    return e


def _validated_args(url: str, timeout: float, max_body_size: int) -> tuple[str, float, int]:
    if not isinstance(url, str):
        raise _invalid("url must be a str")
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        raise _invalid("timeout must be a number")
    try:
        finite = math.isfinite(timeout)  # OverflowError for an int too large for a float
    except OverflowError:
        finite = False
    if not finite or not 0 < timeout <= MAX_TIMEOUT:
        raise _invalid(f"timeout must be greater than 0 and at most {MAX_TIMEOUT:g} seconds")
    if isinstance(max_body_size, bool) or not isinstance(max_body_size, int):
        raise _invalid("max_body_size must be an integer")
    if not 0 <= max_body_size <= _U64_MAX:
        raise _invalid("max_body_size must be between 0 and 2**64 - 1")
    return url, float(timeout), max_body_size


class Client:
    def __init__(self) -> None:
        self._engine = _native.Engine()

    def get(
        self,
        url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_body_size: int = DEFAULT_MAX_BODY_SIZE,
    ) -> Response:
        u, t, m = _validated_args(url, timeout, max_body_size)
        handle = self._engine.send_blocking("GET", u, [], None, t)
        try:
            return Response(handle.status, Headers(handle.headers), handle.read_all(m))
        finally:
            handle.close()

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
    def __init__(self) -> None:
        self._engine = _native.Engine()

    async def get(
        self,
        url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_body_size: int = DEFAULT_MAX_BODY_SIZE,
    ) -> Response:
        u, t, m = _validated_args(url, timeout, max_body_size)
        handle = await self._engine.send_async("GET", u, [], None, t)
        try:
            return Response(handle.status, Headers(handle.headers), await handle.read_all_async(m))
        finally:
            handle.close()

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
