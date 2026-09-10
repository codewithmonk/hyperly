import gzip

import pytest
from hyperly import AsyncClient, BodyTooLargeError, Client, DecodingError

from tests.support.compressed import PLAIN, SAMPLES
from tests.support.server import Route, TestServer


def serve(server: TestServer, encoding: str, body: bytes, path: str = "/c") -> str:
    return server.route(path, Route(headers=[("Content-Encoding", encoding)], body=body))


@pytest.mark.parametrize("encoding", list(SAMPLES))
async def test_decodes(server: TestServer, encoding: str) -> None:
    url = serve(server, encoding, SAMPLES[encoding])
    for r in (Client().get(url), await AsyncClient().get(url)):
        assert r.content == PLAIN
        assert "content-encoding" not in r.headers and "content-length" not in r.headers
    offered = server.recorded[0].get_all("accept-encoding")[0]
    assert {"gzip", "deflate", "br", "zstd"} <= {p.strip() for p in offered.split(",")}


@pytest.mark.parametrize("encoding", list(SAMPLES))
@pytest.mark.parametrize("damage", ["truncated", "garbage"])
async def test_damaged_data(server: TestServer, encoding: str, damage: str) -> None:
    data = SAMPLES[encoding]
    url = serve(server, encoding, data[: len(data) // 2] if damage == "truncated" else b"not compressed at all")
    with pytest.raises(DecodingError):
        Client().get(url)
    with pytest.raises(DecodingError):
        await AsyncClient().get(url)


def test_limit_counts_decoded_bytes(server: TestServer) -> None:
    bomb = gzip.compress(b"\x00" * (20 * 1024 * 1024))
    url = serve(server, "gzip", bomb)
    assert len(bomb) < 100_000
    with pytest.raises(BodyTooLargeError):
        Client().get(url, max_body_size=1024 * 1024)


@pytest.mark.parametrize("level", ["client", "request"])
def test_own_accept_encoding_gets_the_body_as_sent(server: TestServer, level: str) -> None:
    url = serve(server, "gzip", SAMPLES["gzip"])
    headers = {"Accept-Encoding": "gzip"}
    r = Client(headers=headers).get(url) if level == "client" else Client().get(url, headers=headers)
    assert r.content == SAMPLES["gzip"]
    assert r.headers["content-encoding"] == "gzip" and r.headers["content-length"] == str(len(SAMPLES["gzip"]))
    assert server.recorded[0].get_all("accept-encoding") == ["gzip"]


@pytest.mark.parametrize("encoding", ["gzip, br", "x-custom"])
def test_stacked_and_unknown_pass_through(server: TestServer, encoding: str) -> None:
    r = Client().get(serve(server, encoding, b"raw"))
    assert r.content == b"raw" and r.headers["content-encoding"] == encoding


def test_head_keeps_headers(server: TestServer) -> None:
    r = Client().head(serve(server, "gzip", SAMPLES["gzip"]))
    assert r.headers["content-encoding"] == "gzip"
    assert r.headers["content-length"] == str(len(SAMPLES["gzip"]))
