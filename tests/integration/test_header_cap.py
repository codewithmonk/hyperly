import pytest
from hyperly import AsyncClient, Client, TransportError

from tests.support.server import Route, TestServer


def _headers(n: int) -> list[tuple[str, bytes | str]]:
    return [(f"X-H{i}", "v") for i in range(n)]


def test_100_headers_ok_150_refused_sync(server: TestServer) -> None:
    ok = server.route("/h100", Route(headers=_headers(95), body=b"ok"))  # + server's own headers < 100
    assert Client().get(ok).content == b"ok"
    too_many = server.route("/h150", Route(headers=_headers(150), body=b"ok"))
    with pytest.raises(TransportError):
        Client().get(too_many)


async def test_150_headers_refused_async(server: TestServer) -> None:
    url = server.route("/h150", Route(headers=_headers(150), body=b"ok"))
    with pytest.raises(TransportError):
        await AsyncClient().get(url)
