from __future__ import annotations

import math
from types import TracebackType
from typing import Self

from hyperly import _native
from hyperly._models import Headers, Response

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_BODY_SIZE = 64 * 1024 * 1024


def _validated_args(timeout: float, max_body_size: int) -> tuple[float, int]:
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        raise _native.InvalidRequestError("timeout must be a number")
    if not math.isfinite(timeout) or timeout <= 0:
        raise _native.InvalidRequestError("timeout must be finite and greater than 0")
    if isinstance(max_body_size, bool) or not isinstance(max_body_size, int) or max_body_size < 0:
        raise _native.InvalidRequestError("max_body_size must be an integer >= 0")
    return float(timeout), max_body_size


def _response(raw: tuple[int, list[tuple[str, str]], bytes]) -> Response:
    status, headers, body = raw
    return Response(status, Headers(headers), body)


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
        t, m = _validated_args(timeout, max_body_size)
        return _response(self._engine.get_blocking(url, t, m))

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
        t, m = _validated_args(timeout, max_body_size)
        return _response(await self._engine.get_async(url, t, m))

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
