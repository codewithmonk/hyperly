import asyncio
import threading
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
    TransportError,
)

from tests.support.server import Route, TestServer


@pytest.fixture
def kept() -> Iterator[TestServer]:
    s = TestServer(keep_alive=True).start()
    yield s
    s.stop()


async def test_sequential_requests_share_one_connection(kept: TestServer) -> None:
    client = Client()
    for _ in range(100):
        client.get(kept.url("/"))
    used = kept.connections
    assert used <= 2  # one spare is possible, see research.md "A second connection"
    aclient = AsyncClient()
    for _ in range(100):
        await aclient.get(kept.url("/"))
    assert kept.connections - used <= 2


async def test_at_most_n_in_progress_async(kept: TestServer) -> None:
    url = kept.route("/d", Route(delay=0.05, body=b"ok"))
    client = AsyncClient(max_requests=10)
    results = await asyncio.gather(*[client.get(url) for _ in range(200)])
    assert len(results) == 200 and 1 < kept.peak <= 10
    assert kept.connections <= 20  # the cap is on requests; spares are possible, but reuse must hold


def test_at_most_n_in_progress_threads(kept: TestServer) -> None:
    url = kept.route("/d", Route(delay=0.05, body=b"ok"))
    client = Client(max_requests=4)
    threads = [threading.Thread(target=client.get, args=(url,)) for _ in range(32)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert len(kept.requests) == 32 and 1 < kept.peak <= 4


async def test_default_limit_is_100(kept: TestServer) -> None:
    url = kept.route("/d", Route(delay=1.0, body=b"ok"))
    client = AsyncClient()
    await asyncio.gather(*[client.get(url) for _ in range(120)])
    assert kept.peak == 100


@pytest.mark.parametrize("release", ["close", "read to the end"])
def test_an_open_stream_holds_its_slot(kept: TestServer, release: str) -> None:
    client = Client(max_requests=1)
    stream = client.get(kept.url("/a"), response_type="stream")
    with pytest.raises(ConnectTimeout):
        client.get(kept.url("/b"), connect_timeout=0.3)
    with pytest.raises(DeadlineExceeded):
        client.get(kept.url("/b"), timeout=0.3)
    assert kept.requests == ["/a"]
    if release == "close":
        stream.close()
    else:
        list(stream.iter_bytes())
    assert client.get(kept.url("/b"), timeout=2).status_code == 200


@pytest.mark.parametrize("status", [200, 204])
def test_an_empty_stream_releases_when_read(kept: TestServer, status: int) -> None:
    client = Client(max_requests=1)
    url = kept.route("/e", Route(status=status))
    stream = client.get(url, response_type="stream")
    assert list(stream.iter_bytes()) == []
    assert client.get(url, timeout=2).status_code == status


async def test_failures_release_the_slot(kept: TestServer) -> None:
    client = AsyncClient(max_requests=1, validate_status=lambda s: s < 400)
    bad = kept.route("/bad", Route(status=500))
    big = kept.route("/big", Route(body=b"x" * 100))
    for url, kw in ((bad, {}), (big, {"max_body_size": 1}), ("http://127.0.0.1:1/", {})):
        with pytest.raises(Exception):  # noqa: B017 - any failure
            await client.get(url, **kw)  # type: ignore[arg-type]
    task = asyncio.create_task(client.get(kept.route("/silent", Route(silent=True))))
    await asyncio.sleep(0.2)
    task.cancel()
    await asyncio.sleep(0.1)
    assert (await client.get(kept.url("/ok"), timeout=2)).status_code == 200


def test_reuse_off(kept: TestServer) -> None:
    client = Client(reuse_connections=False)
    for _ in range(3):
        client.get(kept.url("/"))
    assert kept.connections == 3


def test_no_idle_connections_allowed(kept: TestServer) -> None:
    client = Client(max_idle_per_host=0)
    for _ in range(3):
        client.get(kept.url("/"))
    assert kept.connections == 3


def test_idle_connections_expire(kept: TestServer) -> None:
    client = Client(idle_timeout=0.2)
    client.get(kept.url("/"))
    time.sleep(0.6)
    client.get(kept.url("/"))
    assert kept.connections == 2


def test_head_uses_its_own_connections(kept: TestServer) -> None:
    client = Client()
    client.get(kept.url("/"))
    client.head(kept.url("/"))
    client.get(kept.url("/"))
    assert kept.connections == 2


@pytest.mark.parametrize("pause", [0.0, 0.05])
def test_a_post_is_never_sent_twice(kept: TestServer, pause: float) -> None:
    kept.route("/warm", Route(body=b"ok", drop_after=True))
    client = Client()
    attempts = 0
    for _ in range(25):
        client.get(kept.url("/warm"))  # pools a connection the server then closes
        time.sleep(pause)
        attempts += 1
        try:
            client.post(kept.url("/once"), text="x")
        except TransportError:
            pass  # failing is allowed; repeating is not
    assert kept.requests.count("/once") <= attempts


@pytest.mark.parametrize(
    "kw",
    [
        {"max_requests": 0}, {"max_requests": -1}, {"max_requests": 1.5}, {"max_requests": None},
        {"max_idle_per_host": -1}, {"max_idle_per_host": "1"},
        {"idle_timeout": 0}, {"idle_timeout": float("inf")}, {"idle_timeout": "1"},
        {"reuse_connections": 1},
    ],
)
def test_bad_pool_settings(kw: dict[str, Any]) -> None:
    for cls in (Client, AsyncClient):
        with pytest.raises(InvalidRequestError):
            cls(**kw)


def test_idle_timeout_none(kept: TestServer) -> None:
    client = Client(idle_timeout=None)
    client.get(kept.url("/"))
    client.get(kept.url("/"))
    assert kept.connections == 1
