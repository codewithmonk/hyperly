import pytest
from hyperly import AsyncClient, BodyTooLargeError, Client

from tests.support.server import CHUNK, Route, TestServer

LIMIT = 100_000


def test_over_limit_sync(server: TestServer) -> None:
    url = server.route("/big", Route(generated_size=50_000_000))
    with pytest.raises(BodyTooLargeError):
        Client().get(url, max_body_size=LIMIT)


async def test_over_limit_async(server: TestServer) -> None:
    url = server.route("/big", Route(generated_size=50_000_000))
    with pytest.raises(BodyTooLargeError):
        await AsyncClient().get(url, max_body_size=LIMIT)


def test_oversized_content_length_rejected_before_reading_body(server: TestServer) -> None:
    url = server.route("/lie", Route(body=b"x" * 10, declared_length=10_000_000))
    with pytest.raises(BodyTooLargeError):
        Client().get(url, max_body_size=LIMIT)
    assert server.sent.get("/lie", 0) <= 10


def test_exactly_at_limit_succeeds(server: TestServer) -> None:
    url = server.route("/exact", Route(generated_size=LIMIT))
    assert len(Client().get(url, max_body_size=LIMIT).content) == LIMIT


def test_one_over_limit_fails(server: TestServer) -> None:
    url = server.route("/over", Route(generated_size=LIMIT + 1))
    with pytest.raises(BodyTooLargeError):
        Client().get(url, max_body_size=LIMIT)


def test_aborts_reading_soon_after_limit(server: TestServer) -> None:
    url = server.route("/stream", Route(generated_size=200_000_000))
    with pytest.raises(BodyTooLargeError):
        Client().get(url, max_body_size=LIMIT)
    # kernel socket buffers hold more than one chunk, so allow generous slack
    assert server.sent.get("/stream", 0) < 100 * 1024 * 1024 + CHUNK
