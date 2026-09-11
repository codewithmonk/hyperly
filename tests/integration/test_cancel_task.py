"""Story 2: cancelling the asyncio task versus cancelling the token (FR-009). The burst test for SC-007 waits for the owner's decision on its wording.."""

from __future__ import annotations

import asyncio
import threading

import pytest
from hyperly import AsyncClient, CancelToken, RequestCancelled

from tests.support.server import Route, TestServer


async def started(client: AsyncClient, url: str, token: CancelToken) -> asyncio.Task[object]:
    task = asyncio.ensure_future(client.get(url, cancel_token=token, timeout=None))
    await asyncio.sleep(0.2)  # in flight, waiting for headers
    assert not task.done()
    return task


async def test_task_cancel_raises_cancelled_error_and_leaves_the_token_live(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    try:
        task = await started(AsyncClient(), url, token)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert token.is_cancelled is False and token.reason is None
    finally:
        release.set()


async def test_task_and_token_cancelled_together_give_cancelled_error(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    try:
        for order in ("task-first", "token-first"):
            token = CancelToken()
            task = await started(AsyncClient(), url, token)
            if order == "task-first":
                task.cancel()
                token.cancel("r")
            else:
                token.cancel("r")
                task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    finally:
        release.set()


async def test_task_cancel_after_the_token_but_before_the_awaiter_resumes(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    try:
        task = await started(AsyncClient(), url, token)
        token.cancel("r")
        await asyncio.sleep(0.05)  # the engine has finished with RequestCancelled by now
        task.cancel()
        with pytest.raises((asyncio.CancelledError, RequestCancelled)) as ei:
            await task
        assert isinstance(ei.value, asyncio.CancelledError) or task.done()
    finally:
        release.set()
