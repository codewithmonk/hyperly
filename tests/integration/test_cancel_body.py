"""Story 6: cancelling while the body is being read drops the connection (FR-006, FR-007, US6)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

import pytest
from hyperly import AsyncClient, CancelToken, Client, RequestCancelled, StreamError

from tests.support.h2_server import H2Server
from tests.support.server import Route, TestServer
from tests.support.tls import ca_and_context

LIMIT = (0.3 if sys.platform == "darwin" else 0.1)  # SC-001; the macOS runners are slow and their timers coarse


async def wait_for_close(server: TestServer, count: int = 1) -> None:
    for _ in range(100):
        if len(server.closed) >= count:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the server never saw the connection close")


async def test_a_buffered_body_that_is_still_arriving_is_cancelled(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    token = CancelToken()
    task = asyncio.ensure_future(AsyncClient().get(url, cancel_token=token, timeout=None))
    await asyncio.sleep(0.3)
    started = time.monotonic()
    token.cancel("stop")
    with pytest.raises(RequestCancelled) as ei:
        await task
    assert time.monotonic() - started < LIMIT
    assert ei.value.response is not None and ei.value.response.status_code == 200  # the head had arrived
    assert ei.value.response.content == b""  # never a partial body
    await wait_for_close(server)


async def test_a_stream_blocked_on_its_next_piece_is_cancelled_at_once(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    token = CancelToken()
    async with AsyncClient().stream("GET", url, cancel_token=token, timeout=None) as response:
        pieces = response.aiter_bytes()
        assert await anext(pieces) == b"ab"
        task = asyncio.ensure_future(anext(pieces))
        await asyncio.sleep(0.3)
        started = time.monotonic()
        token.cancel("stop")
        with pytest.raises(RequestCancelled) as ei:
            await task
        assert time.monotonic() - started < LIMIT
        assert ei.value.reason == "stop"
    await wait_for_close(server)


async def test_a_stream_nobody_is_reading_is_closed_and_its_slot_freed_at_once(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    ok = server.route("/ok", Route(body=b"fine"))
    token = CancelToken()
    client = AsyncClient(max_requests=1)
    async with client.stream("GET", url, cancel_token=token, timeout=None) as response:
        token.cancel("stop")
        await wait_for_close(server)  # no read was under way
        assert (await asyncio.wait_for(client.get(ok), 2)).text == "fine"  # the only slot was freed
        with pytest.raises(RequestCancelled) as ei:
            await anext(response.aiter_bytes())
        assert ei.value.reason == "stop"


async def test_close_still_wins_over_a_read_after_cancel(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    token = CancelToken()
    response = await AsyncClient().request("GET", url, cancel_token=token, timeout=None, response_type="stream")
    token.cancel()
    await response.aclose()
    with pytest.raises(StreamError):
        await anext(response.aiter_bytes())


async def test_a_partly_received_body_is_not_reused_and_a_complete_one_is() -> None:
    server = TestServer(keep_alive=True).start()
    try:
        stuck = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
        ok = server.route("/ok", Route(body=b"fine"))
        client = AsyncClient()
        token = CancelToken()
        task = asyncio.ensure_future(client.get(stuck, cancel_token=token, timeout=None))
        await asyncio.sleep(0.3)
        token.cancel()
        with pytest.raises(RequestCancelled):
            await task
        assert (await client.get(ok)).text == "fine"
        assert server.connections == 2  # the dirty connection was not reused
        again = CancelToken()
        assert (await client.get(ok, cancel_token=again)).text == "fine"
        again.cancel()  # after completion: nothing
        assert (await client.get(ok)).text == "fine"
        assert server.connections == 2  # the complete one was
    finally:
        server.stop()


def test_a_sync_stream_blocked_on_its_next_piece_is_cancelled_from_another_thread(server: TestServer) -> None:
    import threading

    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    token = CancelToken()
    with Client().stream("GET", url, cancel_token=token, timeout=None) as response:
        pieces = response.iter_bytes()
        assert next(pieces) == b"ab"
        timer = threading.Timer(0.3, token.cancel, args=("stop",))
        timer.start()
        started = time.monotonic()
        with pytest.raises(RequestCancelled):
            next(pieces)
        assert time.monotonic() - started < 0.3 + LIMIT
        timer.join()


H2_CLIENT = """
import asyncio, sys, hyperly

async def main(base):
    client = hyperly.AsyncClient()
    await client.get(base + "/fast")  # the connection is known to speak HTTP/2 from here on, so it is shared
    token = hyperly.CancelToken()
    held = asyncio.ensure_future(client.get(base + "/hold", cancel_token=token, timeout=None))
    slow = [asyncio.ensure_future(client.get(base + "/slow", timeout=None)) for _ in range(2)]
    await asyncio.sleep(0.3)
    token.cancel("stop")
    out = await asyncio.gather(held, *slow, return_exceptions=True)
    print(type(out[0]).__name__, [r.status_code for r in out[1:]])

asyncio.run(main(sys.argv[1]))
"""


@pytest.mark.skipif(sys.platform != "linux", reason="SSL_CERT_FILE is honoured by the Linux verifier only")
def test_one_cancelled_http2_stream_stops_while_the_others_on_the_connection_complete(tmp_path: Path) -> None:
    ca_pem, context = ca_and_context(tmp_path)
    server = H2Server(context)
    try:
        out = subprocess.run(
            [sys.executable, "-c", H2_CLIENT, server.url("")],
            env={"SSL_CERT_FILE": str(ca_pem), "PATH": ""},
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, out.stderr
        assert out.stdout.split() == ["RequestCancelled", "[200,", "200]"]
        assert server.connections == 1  # all three shared one connection
        assert len(server.resets) == 1  # only the cancelled stream was reset
        assert server.answered == ["/fast", "/slow", "/slow"]
    finally:
        server.stop()
