import pytest
from hyperly import AsyncClient, Client, InvalidRequestError

from tests.support.server import TestServer

BAD = [{"timeout": 0}, {"timeout": -1}, {"timeout": float("nan")}, {"timeout": float("inf")}, {"max_body_size": -1},
       {"timeout": 1e300}, {"max_body_size": 2**64}]


@pytest.mark.parametrize("kw", BAD)
def test_sync(server: TestServer, kw: dict[str, float]) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(server.url("/"), **kw)  # type: ignore[arg-type]
    assert server.connections == 0


@pytest.mark.parametrize("kw", BAD)
async def test_async(server: TestServer, kw: dict[str, float]) -> None:
    with pytest.raises(InvalidRequestError):
        await AsyncClient().get(server.url("/"), **kw)  # type: ignore[arg-type]
    assert server.connections == 0
