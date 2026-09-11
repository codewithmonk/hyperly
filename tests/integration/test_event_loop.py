import asyncio
import os
import time

from hyperly import AsyncClient

from tests.support.server import Route, TestServer

MAX_GAP = float(os.environ.get("HEARTBEAT_MAX_GAP_MS", "50")) / 1000


async def max_gap_during(make) -> float:  # type: ignore[no-untyped-def]
    """Best of up to 3 tries: blocking in the library repeats, a stalled CI machine does not."""
    best = float("inf")
    for _ in range(3):
        best = min(best, await _one_gap(make()))
        if best < MAX_GAP:
            break
    return best


async def _one_gap(coro) -> float:  # type: ignore[no-untyped-def]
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
    assert await max_gap_during(lambda: AsyncClient().get(url)) < MAX_GAP


async def test_a_blocked_loop_is_still_caught() -> None:
    async def block() -> None:
        time.sleep(MAX_GAP * 2)  # noqa: ASYNC251  (blocking on purpose)

    assert await max_gap_during(block) >= MAX_GAP
