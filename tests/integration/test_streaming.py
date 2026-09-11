import asyncio
import gzip
import time

import pytest
from hyperly import (
    AsyncClient,
    BodyTooLargeError,
    Client,
    DeadlineExceeded,
    DecodingError,
    ReceiveTimeout,
    StatusError,
    StreamError,
    TransportError,
)

from tests.support.compressed import PLAIN, SAMPLES
from tests.support.server import Route, TestServer


def slow(server: TestServer, body: bytes = b"abcdef") -> str:
    return server.route("/slow", Route(body=body, trickle=0.1))


async def test_head_arrives_before_the_body(server: TestServer) -> None:
    url = slow(server, b"x" * 10)
    started = time.monotonic()
    with Client().stream("GET", url) as r:
        assert r.status_code == 200 and r.headers["content-length"] == "10"
        assert time.monotonic() - started < 0.5 and r.elapsed.total_seconds() < 0.5
        assert b"".join(r.iter_bytes()) == b"x" * 10
    async with AsyncClient().stream("GET", url) as r:
        assert time.monotonic() - started < 2.5
        assert b"".join([piece async for piece in r.aiter_bytes()]) == b"x" * 10


async def test_text_lines_and_data(server: TestServer) -> None:
    body = "one\r\ntwo é\nthree".encode()
    url = server.route("/t", Route(headers=[("Content-Type", "text/plain; charset=utf-8")], body=body, trickle=0.001))
    with Client().stream("GET", url) as r:
        assert "".join(r.iter_text()) == body.decode()
    with Client().stream("GET", url) as r:
        assert list(r.iter_lines()) == ["one", "two é", "three"]
    with Client().stream("GET", url) as r:
        assert b"".join(r.data) == body  # type: ignore[arg-type]
    async with AsyncClient().stream("GET", url) as r:
        assert [line async for line in r.aiter_lines()] == ["one", "two é", "three"]
    async with AsyncClient().stream("GET", url) as r:
        assert "".join([t async for t in r.aiter_text()]) == body.decode()
    async with AsyncClient().stream("GET", url) as r:
        assert b"".join([p async for p in r.data]) == body  # type: ignore[attr-defined]


def test_compressed_stream_arrives_in_large_pieces(server: TestServer) -> None:
    body = gzip.compress(bytes(4 * 1024 * 1024))
    url = server.route("/zeros", Route(headers=[("Content-Encoding", "gzip")], body=body))
    with Client().stream("GET", url) as r:
        pieces = [len(p) for p in r.iter_bytes()]
    assert sum(pieces) == 4 * 1024 * 1024 and len(pieces) < 200  # not one call per 4 KiB


def test_damaged_stream_raises_after_the_good_part(server: TestServer) -> None:
    body = gzip.compress(bytes(1024 * 1024))
    url = server.route("/cut", Route(headers=[("Content-Encoding", "gzip")], body=body[: len(body) // 2]))
    with Client().stream("GET", url) as r, pytest.raises(DecodingError):
        list(r.iter_bytes())


def test_compressed_stream(server: TestServer) -> None:
    url = server.route("/z", Route(headers=[("Content-Encoding", "gzip")], body=SAMPLES["gzip"]))
    with Client().stream("GET", url) as r:
        assert b"".join(r.iter_bytes()) == PLAIN


def test_buffered_responses_iterate_too(server: TestServer) -> None:
    r = Client().get(server.route("/b", Route(body=b"a\nb")))
    assert list(r.iter_bytes()) == [b"a\nb"] and list(r.iter_lines()) == ["a", "b"]


@pytest.mark.parametrize("how", ["break", "raise", "unread"])
async def test_leaving_the_block_releases_the_connection(server: TestServer, how: str) -> None:
    url = server.route("/big", Route(generated_size=200 * 1024 * 1024))
    client = Client()
    try:
        with client.stream("GET", url) as r:
            if how != "unread":
                next(iter(r.iter_bytes()))
            if how == "raise":
                raise LookupError
    except LookupError:
        pass
    with pytest.raises(StreamError):
        next(iter(r.iter_bytes()))
    try:
        async with AsyncClient().stream("GET", url) as ar:
            if how != "unread":
                await anext(ar.aiter_bytes())
            if how == "raise":
                raise LookupError
    except LookupError:
        pass
    with pytest.raises(StreamError):
        await anext(ar.aiter_bytes())
    await asyncio.sleep(0.5)
    sent = server.sent["/big"]
    await asyncio.sleep(0.5)
    assert server.sent["/big"] == sent < 100 * 1024 * 1024  # the server could not keep sending


def test_reading_twice_or_as_bytes_raises(server: TestServer) -> None:
    url = server.route("/b", Route(body=b"abc"))
    with Client().stream("GET", url) as r:
        with pytest.raises(StreamError):
            _ = r.content
        assert list(r.iter_bytes()) == [b"abc"]
        for read in (lambda: list(r.iter_bytes()), lambda: r.text, r.json):
            with pytest.raises(StreamError) as caught:
                read()
            assert caught.value.category == "stream"


async def test_wrong_kind_of_iteration(server: TestServer) -> None:
    url = server.route("/b", Route(body=b"abc"))
    with Client().stream("GET", url) as r, pytest.raises(StreamError):
        await anext(r.aiter_bytes())
    async with AsyncClient().stream("GET", url) as r:
        with pytest.raises(StreamError):
            next(iter(r.iter_bytes()))


async def test_stream_without_a_block(server: TestServer) -> None:
    url = server.route("/b", Route(body=b"abc"))
    r = Client().get(url, response_type="stream")
    assert list(r.iter_bytes()) == [b"abc"]
    r.close()
    r.close()
    ar = await AsyncClient(response_type="stream").get(url)
    await ar.aclose()
    with pytest.raises(StreamError):
        await anext(ar.aiter_bytes())


async def test_cut_connection_is_an_error_not_an_end(server: TestServer) -> None:
    url = server.route("/cut", Route(body=b"x" * 100, truncate_after=10))
    with Client().stream("GET", url) as r:
        with pytest.raises(TransportError) as caught:
            list(r.iter_bytes())
        assert caught.value.request is not None
    async with AsyncClient().stream("GET", url) as r:
        with pytest.raises(TransportError):
            [p async for p in r.aiter_bytes()]


def test_stream_limits(server: TestServer) -> None:
    url = server.route("/big", Route(generated_size=70 * 1024 * 1024))
    with Client().stream("GET", url) as r:  # no size cap unless one is set
        assert sum(map(len, r.iter_bytes())) == 70 * 1024 * 1024
    with Client(max_body_size=1000).stream("GET", url) as r, pytest.raises(BodyTooLargeError):
        list(r.iter_bytes())


def test_stream_timeouts(server: TestServer) -> None:
    stuck = server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True))
    with Client().stream("GET", stuck, receive_timeout=0.3) as r, pytest.raises(ReceiveTimeout):
        list(r.iter_bytes())
    with Client().stream("GET", slow(server, b"x" * 50), timeout=0.4) as r, pytest.raises(DeadlineExceeded):
        list(r.iter_bytes())


def test_a_paused_reader_is_not_a_receive_timeout(server: TestServer) -> None:
    url = server.route("/big", Route(generated_size=8 * 1024 * 1024))
    with Client().stream("GET", url, receive_timeout=0.3) as r:
        total = 0
        for i, piece in enumerate(r.iter_bytes()):
            total += len(piece)
            if i == 1:
                time.sleep(0.6)
    assert total == 8 * 1024 * 1024


def test_stream_defaults() -> None:
    from hyperly._client import _prepare
    from hyperly._config import Settings

    call = _prepare(Settings(), "GET", "http://h.test/", {"response_type": "stream"})
    assert call.send[6] == (None, 30.0, None, 30.0) and call.limit is None
    call = _prepare(Settings(timeout=5.0), "GET", "http://h.test/", {"response_type": "stream"})
    assert call.send[6] == (5.0, 30.0, None, 30.0)


async def test_status_rule_on_entry(server: TestServer) -> None:
    url = server.route("/no", Route(status=500, body=b'{"why": 1}', headers=[("Content-Type", "application/json")]))
    with pytest.raises(StatusError) as caught, Client(validate_status=lambda s: s < 400).stream("GET", url):
        pytest.fail("the block must not run")
    assert caught.value.response is not None and caught.value.response.data == {"why": 1}
    with pytest.raises(StatusError):
        async with AsyncClient(validate_status=lambda s: s < 400).stream("GET", url):
            pytest.fail("the block must not run")


def test_rejected_stream_error_body_is_capped(server: TestServer) -> None:
    url = server.route("/huge", Route(status=500, generated_size=80 * 1024 * 1024))
    with pytest.raises(StatusError) as caught, Client().stream("GET", url, validate_status=lambda s: False):
        pass
    assert caught.value.response is not None and caught.value.response.content == b""


def test_raise_for_status_on_an_open_stream_reads_nothing(server: TestServer) -> None:
    url = server.route("/no", Route(status=500, body=b"why"))
    with Client().stream("GET", url) as r:
        with pytest.raises(StatusError) as caught:
            r.raise_for_status()
        assert caught.value.response is r
        assert b"".join(r.iter_bytes()) == b"why"  # still usable


@pytest.mark.parametrize(("method", "status"), [("GET", 204), ("GET", 304), ("HEAD", 200), ("GET", 200)])
async def test_empty_streams(server: TestServer, method: str, status: int) -> None:
    url = server.route("/e", Route(status=status))
    with Client().stream(method, url) as r:
        assert list(r.iter_bytes()) == []
    async with AsyncClient().stream(method, url) as r:
        assert [p async for p in r.data] == []  # type: ignore[attr-defined]


def test_over_long_line_error_has_its_context(server: TestServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("hyperly._models.DEFAULT_MAX_BODY_SIZE", 10)
    url = server.route("/long", Route(body=b"x" * 100))
    with Client().stream("GET", url) as response:
        with pytest.raises(BodyTooLargeError) as caught:
            list(response.iter_lines())
        error = caught.value
        assert error.host == "127.0.0.1" and "127.0.0.1" in str(error)
        assert error.request is response.request and error.response is response
