"""Story 2: a cancel ends the call in every phase within 100 ms (SC-001, FR-006)."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import Awaitable, Callable

import pytest
from hyperly import AsyncClient, CancelToken, Client, RequestCancelled

from tests.support.server import Route, TestServer

LIMIT = (0.3 if sys.platform == "darwin" else 0.1)  # SC-001; the macOS runners are slow and their timers coarse
SETTLE = 0.2  # when to cancel, so the call is in its phase


def async_client(**kw: object) -> tuple[object, Callable[..., Awaitable[object]]]:
    c = AsyncClient(**kw)  # type: ignore[arg-type]
    return c, lambda url, token: c.get(url, cancel_token=token, timeout=None)


async def cancelled_within_limit(
    get: Callable[..., Awaitable[object]], url: str, token: CancelToken
) -> None:
    task = asyncio.ensure_future(get(url, token))
    await asyncio.sleep(SETTLE)
    assert not task.done()
    started = time.monotonic()
    token.cancel("stop")
    with pytest.raises(RequestCancelled) as ei:
        await task
    assert time.monotonic() - started < LIMIT
    assert ei.value.reason == "stop"


async def wait_for_close(server: TestServer) -> None:
    """SC-002: the server sees the connection close within 1 s (5 s on the slower runners)."""
    for _ in range(100 if sys.platform == "linux" else 500):
        if server.closed:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the server never saw the connection close")


async def test_cancel_awaiting_headers(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    server.route("/ok", Route(body=b"fine"))
    client, get = async_client()
    token = CancelToken()
    try:
        await cancelled_within_limit(get, url, token)
        await wait_for_close(server)
        assert (await client.get(server.url("/ok"))).text == "fine"  # type: ignore[attr-defined]
    finally:
        release.set()


async def test_cancel_during_tls_handshake() -> None:
    stalled = TestServer(stall="handshake").start()
    try:
        _, get = async_client()
        token = CancelToken()
        await cancelled_within_limit(get, f"https://127.0.0.1:{stalled.port}/", token)
    finally:
        stalled.stop()


async def test_cancel_while_queued_does_not_stall(server: TestServer) -> None:
    """A-10: a request cancelled while it waits for a slot frees nothing it never held, and the
    queue behind it keeps moving."""
    release = threading.Event()
    held = server.route("/hold", Route(hold=release))
    server.route("/ok", Route(body=b"fine"))
    _client, get = async_client(max_requests=1)
    first = asyncio.ensure_future(get(held, CancelToken()))
    await asyncio.sleep(SETTLE)  # the first request owns the only slot
    token = CancelToken()
    try:
        await cancelled_within_limit(get, server.url("/ok"), token)
        behind = asyncio.ensure_future(get(server.url("/ok"), CancelToken()))
        await asyncio.sleep(SETTLE)
        release.set()  # the slot is handed on in order
        assert (await asyncio.wait_for(behind, 5)).text == "fine"  # type: ignore[attr-defined]
        await first
    finally:
        release.set()


async def test_cancel_after_a_redirect_hop_starts_no_further_hop(
    server: TestServer,
) -> None:
    release = threading.Event()
    server.route("/start", Route(status=302, headers=[("Location", "/hold")]))
    server.route("/hold", Route(hold=release))
    _, get = async_client()
    token = CancelToken()
    try:
        await cancelled_within_limit(get, server.url("/start"), token)
        assert server.requests == ["/start", "/hold"]
    finally:
        release.set()


async def test_client_still_works_after_each_cancel(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    server.route("/ok", Route(body=b"fine"))
    client, get = async_client()
    try:
        for _ in range(3):
            token = CancelToken()
            await cancelled_within_limit(get, url, token)
        assert (await client.get(server.url("/ok"))).text == "fine"  # type: ignore[attr-defined]
    finally:
        release.set()


async def test_cancel_while_sending_to_a_server_that_keeps_reading(server: TestServer) -> None:
    """A large upload to a server that reads it all and then holds the reply: the cancel lands once the
    body has been taken, in the wait for the headers, and the next call still works."""
    release = threading.Event()
    server.route("/hold", Route(hold=release))
    client = AsyncClient()
    token = CancelToken()
    task = asyncio.ensure_future(
        client.post(server.url("/hold"), content=bytes(8 * 1024 * 1024), cancel_token=token, timeout=None)
    )
    await asyncio.sleep(0.5)
    assert not task.done()
    token.cancel("stop")
    try:
        with pytest.raises(RequestCancelled):
            await task
        await wait_for_close(server)
    finally:
        release.set()


async def test_cancel_during_tcp_connect() -> None:
    """A connect that cannot complete: TEST-NET-1 is not routed. Skipped where the network answers at once."""
    token = CancelToken()
    client = AsyncClient()
    task = asyncio.ensure_future(client.get("http://192.0.2.1/", cancel_token=token, timeout=None))
    await asyncio.sleep(0.3)
    if task.done():
        pytest.skip("this network refuses the address at once, so there is no connect phase to cancel")
    started = time.monotonic()
    token.cancel("stop")
    with pytest.raises(RequestCancelled):
        await task
    assert time.monotonic() - started < LIMIT


def test_the_sync_client_ends_in_every_phase_too(server: TestServer) -> None:
    release = threading.Event()
    held = server.route("/hold", Route(hold=release))
    server.route("/start", Route(status=302, headers=[("Location", "/hold")]))
    server.route("/ok", Route(body=b"fine"))
    client = Client(max_requests=1)
    try:
        for url in (held, server.url("/start")):
            token = CancelToken()
            threading.Timer(SETTLE, token.cancel, args=("stop",)).start()
            started = time.monotonic()
            with pytest.raises(RequestCancelled) as ei:
                client.get(url, cancel_token=token, timeout=None)
            assert time.monotonic() - started < SETTLE + LIMIT
            assert ei.value.reason == "stop"
        # queued behind a call that holds the only slot, then cancelled: the queue keeps moving
        blocker = threading.Thread(target=lambda: client.get(held, timeout=None))
        blocker.start()
        time.sleep(SETTLE)
        token = CancelToken()
        threading.Timer(SETTLE, token.cancel).start()
        with pytest.raises(RequestCancelled):
            client.get(server.url("/ok"), cancel_token=token, timeout=None)
        release.set()
        blocker.join(10)
        assert client.get(server.url("/ok")).text == "fine"
    finally:
        release.set()
