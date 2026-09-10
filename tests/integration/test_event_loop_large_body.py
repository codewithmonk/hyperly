from hyperly import AsyncClient

from tests.integration.test_event_loop import MAX_GAP, max_gap_during
from tests.support.server import Route, TestServer


async def test_large_body_does_not_block_loop(server: TestServer) -> None:
    size = 32 * 1024 * 1024
    url = server.route("/large", Route(generated_size=size))

    async def go() -> int:
        return len((await AsyncClient().get(url)).content)

    gap = await max_gap_during(go())
    assert gap < MAX_GAP
