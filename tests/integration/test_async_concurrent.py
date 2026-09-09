import asyncio

from hyperly import AsyncClient

from tests.support.server import TestServer


async def test_20_concurrent_gets_do_not_mix(server: TestServer) -> None:
    c = AsyncClient()
    paths = [f"/p{i}" for i in range(20)]
    rs = await asyncio.gather(*(c.get(server.url(p)) for p in paths))
    assert [r.content for r in rs] == [p.encode() for p in paths]
