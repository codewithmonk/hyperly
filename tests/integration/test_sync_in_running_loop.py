import time

from hyperly import Client

from tests.support.server import Route, TestServer


async def test_sync_get_inside_loop_works_and_blocks_it(server: TestServer) -> None:
    url = server.route("/slow", Route(delay=0.3, body=b"ok"))
    t = time.monotonic()
    r = Client().get(url)
    assert r.content == b"ok"
    assert 0.25 <= time.monotonic() - t < 2
