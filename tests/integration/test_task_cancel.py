import asyncio
import time

import pytest
from hyperly import AsyncClient

from tests.support.server import Route, TestServer


@pytest.mark.parametrize("phase", ["awaiting_headers", "connect"])
async def test_cancel_returns_promptly(server: TestServer, phase: str) -> None:
    # "connect": a non-routable address keeps the connect pending
    url = (
        server.route("/silent", Route(silent=True))
        if phase == "awaiting_headers"
        else "http://10.255.255.1:81/"
    )
    task = asyncio.create_task(AsyncClient().get(url))
    await asyncio.sleep(0.2)
    t = time.monotonic()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert time.monotonic() - t < 0.1
    ok = await AsyncClient().get(server.url("/after"))  # loop still healthy
    assert ok.content == b"/after"
