import pytest
from hyperly import AsyncClient, Client, HyperlyError

from tests.support.server import TestServer


def test_close_is_idempotent_and_get_after_close_raises(server: TestServer) -> None:
    c = Client()
    c.close()
    c.close()
    with pytest.raises(HyperlyError):
        c.get(server.url("/"))


def test_context_manager_closes(server: TestServer) -> None:
    with Client() as c:
        assert c.get(server.url("/x")).content == b"/x"
    with pytest.raises(HyperlyError):
        c.get(server.url("/"))


async def test_async_lifecycle(server: TestServer) -> None:
    async with AsyncClient() as c:
        assert (await c.get(server.url("/x"))).content == b"/x"
    await c.aclose()
    with pytest.raises(HyperlyError):
        await c.get(server.url("/"))
