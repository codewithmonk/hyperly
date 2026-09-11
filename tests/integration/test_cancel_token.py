"""Story 1: the token, and a pre-cancelled token never reaching the network."""

from __future__ import annotations

import asyncio
import threading
import time

import hyperly
import pytest
from hyperly import (
    AsyncClient,
    CancelToken,
    Client,
    HyperlyError,
    InvalidRequestError,
    RequestCancelled,
)

from tests.support.server import TestServer

VERBS = ["get", "post", "put", "patch", "delete", "head", "options"]


def test_new_token_is_live() -> None:
    t = CancelToken()
    assert t.is_cancelled is False
    assert t.reason is None


def test_cancel_records_the_reason_unchanged() -> None:
    t = CancelToken()
    why = {"user": "closed the screen"}
    t.cancel(why)
    assert t.is_cancelled is True
    assert t.reason is why


def test_cancel_twice_keeps_the_first_reason() -> None:
    t = CancelToken()
    t.cancel("first")
    t.cancel("second")
    t.cancel()
    assert t.reason == "first"


def test_cancel_without_a_reason_then_with_one_keeps_none() -> None:
    t = CancelToken()
    t.cancel()
    t.cancel("late")
    assert t.is_cancelled and t.reason is None


def test_there_is_no_reset() -> None:
    t = CancelToken()
    t.cancel("x")
    assert not any(hasattr(t, n) for n in ("reset", "clear", "uncancel"))
    assert t.is_cancelled


def test_cancel_from_many_threads_keeps_one_reason() -> None:
    t = CancelToken()
    barrier = threading.Barrier(16)

    def go(i: int) -> None:
        barrier.wait()
        t.cancel(i)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(16)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert t.is_cancelled and t.reason in range(16)


def test_raise_if_cancelled() -> None:
    t = CancelToken()
    t.raise_if_cancelled()  # live: nothing happens
    t.cancel("why")
    with pytest.raises(RequestCancelled) as info:
        t.raise_if_cancelled()
    e = info.value
    assert e.reason == "why" and e.category == "cancelled"
    assert e.request is None and e.response is None and e.host is None
    assert "why" not in str(e)


def test_no_callbacks_are_offered() -> None:
    t = CancelToken()
    for name in ("add_callback", "add_done_callback", "on_cancel", "register", "subscribe", "callbacks"):
        assert not hasattr(t, name), name


def test_wait_times_out_while_live_and_returns_at_once_when_cancelled() -> None:
    t = CancelToken()
    start = time.monotonic()
    assert t.wait(0.15) is False
    assert 0.14 <= time.monotonic() - start < 0.6
    t.cancel()
    start = time.monotonic()
    assert t.wait() is True
    assert t.wait(0) is True
    assert time.monotonic() - start < 0.1


def test_wait_ends_when_another_thread_cancels() -> None:
    t = CancelToken()
    threading.Timer(0.1, t.cancel).start()
    start = time.monotonic()
    assert t.wait(5) is True
    assert time.monotonic() - start < 1


def test_wait_rejects_a_negative_timeout() -> None:
    with pytest.raises(ValueError):
        CancelToken().wait(-1)


async def test_wait_async_ends_on_cancel_and_is_immediate_when_already_cancelled() -> None:
    t = CancelToken()
    asyncio.get_running_loop().call_later(0.1, t.cancel)
    await asyncio.wait_for(t.wait_async(), 5)
    start = time.monotonic()
    await t.wait_async()
    assert time.monotonic() - start < 0.1


async def test_wait_async_is_cancellable_with_the_task() -> None:
    t = CancelToken()
    task = asyncio.create_task(t.wait_async())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not t.is_cancelled


@pytest.mark.parametrize("verb", VERBS)
def test_pre_cancelled_sync_call_never_reaches_the_server(server: TestServer, verb: str) -> None:
    t = CancelToken()
    t.cancel("never send")
    with pytest.raises(RequestCancelled) as info:
        getattr(Client(), verb)(server.url("/x?secret=1"), cancel_token=t)
    e = info.value
    assert e.reason == "never send" and e.host == "127.0.0.1"
    assert e.request is not None and e.request.method == verb.upper()
    assert "never send" not in str(e) and "secret" not in str(e)
    assert server.connections == 0 and server.requests == []


@pytest.mark.parametrize("verb", VERBS)
async def test_pre_cancelled_async_call_never_reaches_the_server(server: TestServer, verb: str) -> None:
    t = CancelToken()
    t.cancel("never send")
    with pytest.raises(RequestCancelled) as info:
        await getattr(AsyncClient(), verb)(server.url("/x"), cancel_token=t)
    assert info.value.reason == "never send"
    assert server.connections == 0 and server.requests == []


def test_pre_cancelled_request_method_and_stream(server: TestServer) -> None:
    t = CancelToken()
    t.cancel()
    c = Client()
    with pytest.raises(RequestCancelled):
        c.request("GET", server.url("/x"), cancel_token=t)
    with pytest.raises(RequestCancelled), c.stream("GET", server.url("/x"), cancel_token=t):
        pass
    assert server.connections == 0


async def test_pre_cancelled_async_request_method_and_stream(server: TestServer) -> None:
    t = CancelToken()
    t.cancel()
    c = AsyncClient()
    with pytest.raises(RequestCancelled):
        await c.request("GET", server.url("/x"), cancel_token=t)
    with pytest.raises(RequestCancelled):
        async with c.stream("GET", server.url("/x"), cancel_token=t):
            pass
    assert server.connections == 0


def test_a_cancelled_token_stays_cancelled_for_every_later_request(server: TestServer) -> None:
    t = CancelToken()
    t.cancel("a")
    c = Client()
    for _ in range(3):
        with pytest.raises(RequestCancelled) as info:
            c.get(server.url("/x"), cancel_token=t)
        assert info.value.reason == "a"
    assert c.get(server.url("/ok")).content == b"/ok"  # the client itself is fine


def test_a_token_that_is_not_cancelled_changes_nothing(server: TestServer) -> None:
    t = CancelToken()
    c = Client()
    with_token = c.get(server.url("/same"), cancel_token=t)
    without = c.get(server.url("/same"))
    assert (with_token.status_code, with_token.content, with_token.headers) == (without.status_code, without.content, without.headers)
    with pytest.raises(hyperly.StatusError) as a:
        c.get(server.url("/e"), validate_status=lambda s: False, cancel_token=t)
    with pytest.raises(hyperly.StatusError) as b:
        c.get(server.url("/e"), validate_status=lambda s: False)
    assert type(a.value) is type(b.value) and a.value.message == b.value.message
    assert not t.is_cancelled


@pytest.mark.parametrize("bad", ["token", 1, object(), True])
def test_something_that_is_not_a_token_is_a_construction_error(server: TestServer, bad: object) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(server.url("/x"), cancel_token=bad)  # type: ignore[arg-type]
    assert server.connections == 0


async def test_something_that_is_not_a_token_is_a_construction_error_async(server: TestServer) -> None:
    with pytest.raises(InvalidRequestError):
        await AsyncClient().get(server.url("/x"), cancel_token="nope")  # type: ignore[arg-type]
    assert server.connections == 0


def test_cancelling_after_the_client_is_closed_is_harmless(server: TestServer) -> None:
    t = CancelToken()
    c = Client()
    c.get(server.url("/x"), cancel_token=t)
    c.close()
    t.cancel("late")
    assert t.is_cancelled
    with pytest.raises(HyperlyError):  # a closed client still refuses new requests, as in 002
        c.get(server.url("/x"))


def test_invalid_requests_win_over_a_cancelled_token(server: TestServer) -> None:
    t = CancelToken()
    t.cancel()
    with pytest.raises(InvalidRequestError):
        Client().get(server.url("/x"), cancel_token=t, timeout="soon")  # type: ignore[arg-type]
