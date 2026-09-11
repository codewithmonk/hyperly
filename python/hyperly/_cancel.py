from __future__ import annotations

from hyperly import _native
from hyperly._models import Request


class CancelToken:
    """Stops the requests it is passed to. Once cancelled it stays cancelled; make a new one to reuse."""

    __slots__ = ("_native", "_reason")

    def __init__(self) -> None:
        self._native = _native.Token()
        # The reason lives here, not in the engine, so the token holds nothing that can refer back to a
        # request. The first `cancel` to reach setdefault wins, and it does so before cancelling.
        self._reason: dict[int, object] = {}

    def cancel(self, reason: object = None) -> None:
        """Never blocks or raises. Later calls change nothing, and the first reason is kept."""
        self._reason.setdefault(0, reason)
        self._native.cancel()

    @property
    def is_cancelled(self) -> bool:
        return self._native.is_cancelled()

    @property
    def reason(self) -> object:
        """What the first `cancel` was given; `None` while the token is live."""
        return self._reason.get(0) if self._native.is_cancelled() else None

    def raise_if_cancelled(self) -> None:
        """For code that runs between the parts of a request: stop with `RequestCancelled`."""
        if self._native.is_cancelled():
            raise cancelled_error(self)

    def wait(self, timeout: float | None = None) -> bool:
        """Blocks until cancelled (True) or `timeout` seconds pass (False). Other threads keep running."""
        return self._native.wait(timeout)

    async def wait_async(self) -> None:
        """Returns once the token is cancelled."""
        await self._native.wait_async()


def cancelled_error(token: CancelToken, request: Request | None = None, host: str | None = None) -> _native.RequestCancelled:
    """The error for a request stopped by `token`. The message never carries the reason (FR-012)."""
    detail = "the request was cancelled"
    message = f"cancelled error for host '{host}': {detail}" if host else f"cancelled error: {detail}"
    e = _native.RequestCancelled(message)
    e.category, e.host, e.message = "cancelled", host, message
    e.reason, e.request = token.reason, request
    return e
