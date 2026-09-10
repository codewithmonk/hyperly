from concurrent.futures import ThreadPoolExecutor

from hyperly import Client

from tests.support.server import TestServer


def test_16_threads_share_one_client(server: TestServer) -> None:
    c = Client()
    paths = [f"/t{i}" for i in range(16)]
    with ThreadPoolExecutor(16) as ex:
        out = list(ex.map(lambda p: c.get(server.url(p)).content, paths))
    assert out == [p.encode() for p in paths]
