import asyncio
import threading
import time

import pytest
from hyperly import AsyncClient, Client, ClientClosedError, HyperlyError

from tests.support.server import Route, TestServer


async def test_closed_client_refuses_without_connecting(server: TestServer) -> None:
    client, aclient = Client(), AsyncClient()
    client.close()
    client.close()
    await aclient.aclose()
    with pytest.raises(ClientClosedError) as caught:
        client.get(server.url("/"))
    assert isinstance(caught.value, HyperlyError) and caught.value.category == "closed"
    assert caught.value.request is not None
    with pytest.raises(ClientClosedError):
        await aclient.get(server.url("/"))
    assert server.connections == 0


async def test_context_managers_close(server: TestServer) -> None:
    with Client() as client:
        client.get(server.url("/"))
    async with AsyncClient() as aclient:
        await aclient.get(server.url("/"))
    with pytest.raises(ClientClosedError):
        client.get(server.url("/"))
    with pytest.raises(ClientClosedError):
        await aclient.get(server.url("/"))


def test_requests_in_progress_finish_and_waiters_fail_at_once(server: TestServer) -> None:
    slow = server.route("/slow", Route(delay=1.0, body=b"done"))
    client = Client(max_requests=1)
    outcome: dict[str, object] = {}

    def run(name: str) -> None:
        started = time.monotonic()
        try:
            outcome[name] = client.get(slow).content
        except ClientClosedError:
            outcome[name] = time.monotonic() - started

    first = threading.Thread(target=run, args=("running",))
    first.start()
    time.sleep(0.2)
    second = threading.Thread(target=run, args=("waiting",))
    second.start()
    time.sleep(0.2)
    client.close()
    second.join(timeout=5)
    waited = outcome["waiting"]
    assert isinstance(waited, float) and waited < 0.6
    first.join(timeout=5)
    assert outcome["running"] == b"done"


async def test_async_waiters_and_open_streams(server: TestServer) -> None:
    url = server.route("/b", Route(body=b"abc"))
    client = AsyncClient(max_requests=1)
    stream = await client.get(url, response_type="stream")
    waiter = asyncio.create_task(client.get(url, timeout=10))
    await asyncio.sleep(0.2)
    await client.aclose()
    with pytest.raises(ClientClosedError):
        await asyncio.wait_for(waiter, 1)
    assert b"".join([p async for p in stream.aiter_bytes()]) == b"abc"
