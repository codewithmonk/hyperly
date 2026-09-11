"""Cancelling a waiting task, phase by phase (FR-032, constitution II).

Not covered: the name lookup, which cannot be stalled without a resolver hook (addendum A-15,
a later feature).
"""

import asyncio
import time
from collections.abc import Coroutine
from typing import Any

import pytest
from hyperly import AsyncClient

from tests.support.server import Route, TestServer


async def cancel_and_check(work: Coroutine[Any, Any, object]) -> None:
    task = asyncio.create_task(work)
    await asyncio.sleep(0.3)
    assert not task.done(), "the request was supposed to be stuck"
    started = time.monotonic()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert time.monotonic() - started < 0.1


async def still_usable(client: AsyncClient, server: TestServer) -> None:
    """With max_requests=1 this also proves the cancelled request gave its slot back."""
    r = await client.get(server.url("/after"), timeout=2)
    assert r.content == b"/after"


@pytest.mark.parametrize("phase", ["connect", "head", "body"])
async def test_cancel_buffered(server: TestServer, phase: str) -> None:
    url = {
        "connect": "http://10.255.255.1:81/",  # not routable: the connect stays pending
        "head": server.route("/silent", Route(silent=True)),
        "body": server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True)),
    }[phase]
    client = AsyncClient(max_requests=1)
    await cancel_and_check(client.get(url))
    await still_usable(client, server)


@pytest.mark.parametrize(("stall", "scheme"), [("handshake", "https"), ("upload", "http")])
async def test_cancel_during_tls_and_send(server: TestServer, stall: str, scheme: str) -> None:
    stuck = TestServer(stall=stall).start()
    try:
        client = AsyncClient(max_requests=1)
        url = f"{scheme}://127.0.0.1:{stuck.port}/"
        await cancel_and_check(client.post(url, content=bytes(32 * 1024 * 1024)))
        await still_usable(client, server)
    finally:
        stuck.stop()


async def test_cancel_while_waiting_for_a_slot(server: TestServer) -> None:
    client = AsyncClient(max_requests=1)
    held = await client.get(server.url("/held"), response_type="stream")
    await cancel_and_check(client.get(server.url("/queued")))
    await held.aclose()
    await still_usable(client, server)
    assert "/queued" not in server.requests


async def test_cancel_a_stream_read(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    client = AsyncClient(max_requests=1)
    response = await client.get(url, response_type="stream", receive_timeout=None)

    async def drain() -> None:
        async for _ in response.aiter_bytes():
            pass

    await cancel_and_check(drain())
    await still_usable(client, server)  # released without anyone calling aclose
