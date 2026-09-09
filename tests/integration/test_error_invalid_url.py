import pytest
from hyperly import AsyncClient, Client, InvalidRequestError

from tests.support.server import TestServer

BAD = ["not a url", "ftp://x/", "http://", "/relative"]


@pytest.mark.parametrize("url", BAD)
def test_sync(server: TestServer, url: str) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(url)
    assert server.connections == 0


@pytest.mark.parametrize("url", BAD)
async def test_async(server: TestServer, url: str) -> None:
    with pytest.raises(InvalidRequestError):
        await AsyncClient().get(url)
    assert server.connections == 0
