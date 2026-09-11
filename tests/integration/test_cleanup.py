import asyncio
import gc
import threading
from collections.abc import Callable

import pytest
from hyperly import AsyncClient, Client, HyperlyError

from tests.conftest import Counts, closed_port
from tests.support.server import Route, TestServer


async def _settle() -> None:
    """Wait until the thread count stops changing (the test server's handler threads wind down)."""
    last = -1
    for _ in range(50):
        n = threading.active_count()
        if n == last:
            return
        last = n
        await asyncio.sleep(0.1)


async def test_no_leaks_after_1000_requests(
    server: TestServer, snapshot: Callable[[int], Counts]
) -> None:
    server.route("/silent", Route(silent=True))
    server.route("/trunc", Route(body=b"x" * 500, truncate_after=10))
    Client().get(server.url("/warm"))  # start the runtime threads before the baseline
    gc.collect()
    await _settle()
    base = snapshot(server.port)
    tasks_before = len(asyncio.all_tasks())

    sync = Client()
    for i in range(250):
        sync.get(server.url(f"/s{i}"))
        with pytest.raises(HyperlyError):
            sync.get(server.url("/trunc"))
    for _ in range(5):  # refused connections: Windows takes ~2 s each, so only a few
        with pytest.raises(HyperlyError):
            sync.get(f"http://127.0.0.1:{closed_port()}/")
    ac = AsyncClient()
    for i in range(250):
        await ac.get(server.url(f"/a{i}"))
        with pytest.raises(HyperlyError):
            await ac.get(server.url("/trunc"))
    for _ in range(20):  # cancelled awaits
        t = asyncio.create_task(ac.get(server.url("/silent")))
        await asyncio.sleep(0.01)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
    for _ in range(50):  # abandoned, never closed
        Client().get(server.url("/ab"))
    server.route("/hop", Route(status=302, headers=[("Location", "/there")]))
    server.route("/no", Route(status=500, body=b"no"))
    server.route("/big", Route(generated_size=4 * 1024 * 1024))
    for _ in range(25):  # redirects, status errors, and streams closed early or just dropped
        sync.get(server.url("/hop"))
        with pytest.raises(HyperlyError):
            sync.get(server.url("/no"), validate_status=lambda s: s < 400)
        with sync.stream("GET", server.url("/big")) as r:
            next(iter(r.iter_bytes()))
        sync.get(server.url("/big"), response_type="stream")  # never closed
        async with ac.stream("GET", server.url("/big")) as ar:
            await anext(ar.aiter_bytes())
        await ac.get(server.url("/big"), response_type="stream")  # never closed
    sync.close()
    await ac.aclose()
    gc.collect()
    await asyncio.sleep(0.2)

    after = snapshot(server.port)
    assert after.connections <= base.connections
    assert after.threads <= base.threads  # fewer is fine: a server thread may outlive the baseline
    assert len(asyncio.all_tasks()) == tasks_before
    assert threading.active_count() <= base.threads
