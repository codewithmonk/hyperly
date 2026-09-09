import asyncio
import os
import time

from hyperly import AsyncClient

from tests.support.server import Route, TestServer

MAX_GAP = float(os.environ.get("HEARTBEAT_MAX_GAP_MS", "50")) / 1000


async def max_gap_during(coro) -> float:  # type: ignore[no-untyped-def]
    gaps: list[float] = []
    stop = False

    async def beat() -> None:
        last = time.monotonic()
        while not stop:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last - 0.01)
            last = now

    t = asyncio.create_task(beat())
    await asyncio.sleep(0.05)
    try:
        await coro
    finally:
        stop = True
        await t
    return max(gaps)


async def test_delayed_response_does_not_block_loop(server: TestServer) -> None:
    url = server.route("/slow", Route(delay=1.0, body=b"ok"))
    assert await max_gap_during(AsyncClient().get(url)) < MAX_GAP
