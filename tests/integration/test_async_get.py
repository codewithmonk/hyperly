from hyperly import AsyncClient, Client

from tests.support.server import Route, TestServer


async def test_async_equals_sync(server: TestServer) -> None:
    url = server.route("/a", Route(headers=[("X-A", "1"), ("X-A", "2")], body=bytes(range(200))))
    sync = Client().get(url)
    got = await AsyncClient().get(url)
    assert got.status_code == sync.status_code
    assert got.content == sync.content
    assert got.headers.get_all("x-a") == sync.headers.get_all("x-a") == ["1", "2"]
