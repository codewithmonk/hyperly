import pytest
from hyperly import AsyncClient, Client, InvalidRequestError

from tests.support.server import TestServer

NAMED = ["get", "post", "put", "patch", "delete", "head", "options"]


@pytest.mark.parametrize("name", NAMED)
def test_named_sync(server: TestServer, name: str) -> None:
    r = getattr(Client(), name)(server.url("/m"))
    assert r.status_code == 200
    assert server.recorded[-1].method == name.upper()
    assert r.content == (b"" if name == "head" else b"/m")


@pytest.mark.parametrize("name", NAMED)
async def test_named_async(server: TestServer, name: str) -> None:
    r = await getattr(AsyncClient(), name)(server.url("/m"))
    assert r.status_code == 200
    assert server.recorded[-1].method == name.upper()


async def test_custom_method(server: TestServer) -> None:
    Client().request("PROPFIND", server.url("/r"))
    await AsyncClient().request("PROPFIND", server.url("/r"))
    assert [r.method for r in server.recorded] == ["PROPFIND", "PROPFIND"]


@pytest.mark.parametrize("method", ["", "GE T", "GET\r\n", None, b"GET"])
async def test_bad_method_never_connects(server: TestServer, method: object) -> None:
    with pytest.raises(InvalidRequestError):
        Client().request(method, server.url("/"))  # type: ignore[arg-type]
    with pytest.raises(InvalidRequestError):
        await AsyncClient().request(method, server.url("/"))  # type: ignore[arg-type]
    assert server.connections == 0
