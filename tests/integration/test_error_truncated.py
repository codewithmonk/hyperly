import pytest
from hyperly import AsyncClient, Client, TransportError

from tests.support.server import Route, TestServer


def test_sync(server: TestServer) -> None:
    url = server.route("/t", Route(body=b"x" * 1000, truncate_after=100))
    with pytest.raises(TransportError):
        Client().get(url)


async def test_async(server: TestServer) -> None:
    url = server.route("/t", Route(body=b"x" * 1000, truncate_after=100))
    with pytest.raises(TransportError):
        await AsyncClient().get(url)
