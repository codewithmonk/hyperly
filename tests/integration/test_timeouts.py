import asyncio
import time
from collections.abc import Iterator
from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    Client,
    ConnectTimeout,
    DeadlineExceeded,
    InvalidRequestError,
    ReceiveTimeout,
    SendTimeout,
    TimeoutError,
    TransportError,
)

from tests.support.server import Route, TestServer

LIMIT = 0.5
BIG = bytes(32 * 1024 * 1024)  # more than library and kernel buffers hold


@pytest.fixture
def stalled(request: pytest.FixtureRequest) -> Iterator[TestServer]:
    server = TestServer(stall=request.param).start()
    yield server
    server.stop()


async def fails_with(expected: type[TimeoutError], method: str, url: str, **kw: Any) -> None:
    """Sync and async raise `expected`, no earlier than the limit and at most 500 ms after it (SC-006)."""
    for is_async in (False, True):
        started = time.monotonic()
        with pytest.raises(expected) as caught:
            if is_async:
                await AsyncClient().request(method, url, **kw)
            else:
                Client().request(method, url, **kw)
        elapsed = time.monotonic() - started
        assert LIMIT <= elapsed <= LIMIT + 0.5, (expected.__name__, is_async, elapsed)
        e = caught.value
        assert type(e) is expected and isinstance(e, TransportError)
        assert e.category == "timeout" and e.host == "127.0.0.1" and e.request is not None


@pytest.mark.parametrize("stalled", ["handshake"], indirect=True)
async def test_connect(stalled: TestServer) -> None:
    await fails_with(ConnectTimeout, "GET", f"https://127.0.0.1:{stalled.port}/", connect_timeout=LIMIT)


@pytest.mark.parametrize("stalled", ["upload"], indirect=True)
async def test_send(stalled: TestServer) -> None:
    await fails_with(SendTimeout, "POST", stalled.url("/"), content=BIG, send_timeout=LIMIT, timeout=None)


async def test_receive_before_the_head(server: TestServer) -> None:
    url = server.route("/silent", Route(silent=True))
    await fails_with(ReceiveTimeout, "GET", url, receive_timeout=LIMIT)
    await fails_with(ReceiveTimeout, "POST", url, text="x", receive_timeout=LIMIT)


async def test_receive_mid_body(server: TestServer) -> None:
    url = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    await fails_with(ReceiveTimeout, "GET", url, receive_timeout=LIMIT)


async def test_trickle_hits_the_deadline_not_the_receive_limit(server: TestServer) -> None:
    url = server.route("/trickle", Route(body=b"x" * 100, trickle=0.1))
    await fails_with(DeadlineExceeded, "GET", url, receive_timeout=LIMIT, timeout=LIMIT)


async def test_deadline_before_the_head(server: TestServer) -> None:
    url = server.route("/silent", Route(silent=True))
    await fails_with(DeadlineExceeded, "GET", url, timeout=LIMIT)


async def test_steady_body_longer_than_the_receive_limit(server: TestServer) -> None:
    url = server.route("/slow", Route(body=b"x" * 12, trickle=0.1))
    assert Client().get(url, receive_timeout=LIMIT).content == b"x" * 12


def test_no_send_phase_without_a_body(server: TestServer) -> None:
    url = server.route("/late", Route(delay=0.4, body=b"ok"))
    assert Client().get(url, send_timeout=0.05).content == b"ok"
    assert Client().post(url, send_timeout=0.05, content=b"").content == b"ok"
    assert Client().post(url, send_timeout=0.05, content=b"small").content == b"ok"


@pytest.mark.parametrize("stalled", ["early"], indirect=True)
async def test_early_response_stops_the_send_limit(stalled: TestServer) -> None:
    r = Client().post(stalled.url("/"), content=BIG, send_timeout=LIMIT, timeout=5)
    assert (r.status_code, r.content) == (413, b"full")


async def test_override_one_and_turn_off(server: TestServer) -> None:
    url = server.route("/late", Route(delay=0.8, body=b"ok"))
    client = Client(timeout=0.3, receive_timeout=5)
    with pytest.raises(DeadlineExceeded):
        client.get(url)
    assert client.get(url, timeout=None).content == b"ok"  # only the deadline changed
    with pytest.raises(ReceiveTimeout):
        client.get(url, timeout=None, receive_timeout=0.3)


async def test_connect_limit_does_not_cover_a_slow_response(server: TestServer) -> None:
    url = server.route("/late", Route(delay=0.6, body=b"ok"))
    assert Client(connect_timeout=0.2).get(url).content == b"ok"


@pytest.mark.parametrize("name", ["timeout", "connect_timeout", "send_timeout", "receive_timeout"])
@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan"), "1", True, 1e300])
def test_bad_values(name: str, value: Any) -> None:
    with pytest.raises(InvalidRequestError):
        Client(**{name: value})
    with pytest.raises(InvalidRequestError):
        Client().get("http://127.0.0.1:1/", **{name: value})


async def test_reading_after_the_deadline_fails_even_if_data_is_waiting(server: TestServer) -> None:
    url = server.route("/ready", Route(body=b"x" * 2000))
    with Client().stream("GET", url, timeout=0.3) as response:
        time.sleep(0.5)  # noqa: ASYNC251  (the sync client half)
        with pytest.raises(DeadlineExceeded):
            list(response.iter_bytes())
    async with AsyncClient().stream("GET", url, timeout=0.3) as response:
        await asyncio.sleep(0.5)
        with pytest.raises(DeadlineExceeded):
            async for _ in response.aiter_bytes():
                pass
