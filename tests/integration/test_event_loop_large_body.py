import asyncio
import time

import pytest
from hyperly import AsyncClient, HyperlyError

from tests.conftest import closed_port
from tests.integration.test_event_loop import MAX_GAP, max_gap_during
from tests.support.server import Route, TestServer


async def test_large_body_does_not_block_loop(server: TestServer) -> None:
    size = 32 * 1024 * 1024
    url = server.route("/large", Route(generated_size=size))

    async def go() -> int:
        return len((await AsyncClient().get(url)).content)

    gap = await max_gap_during(go)
    assert gap < MAX_GAP


async def test_starting_a_large_upload_does_not_block_loop() -> None:
    payload = b"x" * (128 * 1024 * 1024)  # copying this takes well over the bound below
    url = f"http://127.0.0.1:{closed_port()}/"  # only the caller's side of the work is timed
    client = AsyncClient()
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        task = asyncio.create_task(client.post(url, content=payload))
        await asyncio.sleep(0)  # the task's first step hands the body to the engine
        best = min(best, time.perf_counter() - started)
        with pytest.raises(HyperlyError):
            await task
    assert best < 0.01
