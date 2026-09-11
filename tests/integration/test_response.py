from datetime import timedelta
from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    BodyTooLargeError,
    Client,
    DecodingError,
    InvalidRequestError,
    Request,
    Response,
)

from tests.support.server import Route, TestServer


def route(server: TestServer, body: bytes, content_type: str | None = None, status: int = 200) -> str:
    headers: list[tuple[str, bytes | str]] = [("Content-Type", content_type)] if content_type else []
    return server.route("/r", Route(status=status, headers=headers, body=body))


async def test_every_attribute(server: TestServer) -> None:
    url = route(server, b'{"a": 1}', "application/json", status=201)
    user = url.replace("//", "//u:pw@") + "?token=secret"
    for r in (Client().post(user, text="x"), await AsyncClient().post(user, text="x")):
        assert (r.status_code, r.reason_phrase) == (201, "X")
        assert r.headers["content-type"] == "application/json"
        assert r.url == url + "?token=secret"
        assert timedelta(0) < r.elapsed < timedelta(seconds=10)
        assert r.history == ()
        assert isinstance(r.request, Request)
        assert (r.request.method, r.request.url, r.request.content) == ("POST", r.url, b"x")
        assert r.request.headers["content-type"] == "text/plain; charset=utf-8"
        assert r.request.headers["authorization"].startswith("Basic ")
        assert "secret" not in repr(r.request) + repr(r) and "pw" not in repr(r.request)
        assert (r.content, r.text, r.json(), r.data) == (b'{"a": 1}', '{"a": 1}', {"a": 1}, {"a": 1})


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("application/json", {"a": "é"}),
        ("application/problem+json; charset=utf-8", {"a": "é"}),
        ("text/plain", '{"a": "é"}'),
        (None, '{"a": "é"}'),
    ],
)
def test_data_follows_content_type(server: TestServer, content_type: str | None, expected: Any) -> None:
    assert Client().get(route(server, '{"a": "é"}'.encode(), content_type)).data == expected


def test_response_type_text_and_bytes(server: TestServer) -> None:
    url = route(server, b"[1]", "application/json")
    assert Client(response_type="text").get(url).data == "[1]"
    assert Client(response_type="text").get(url, response_type="bytes").data == b"[1]"
    assert Client().get(url, response_type="json").data == [1]


@pytest.mark.parametrize(
    ("content_type", "body", "text"),
    [
        ("text/plain; charset=latin-1", b"\xe9", "é"),
        ("text/plain; charset=utf-16", "hi".encode("utf-16"), "hi"),
        ("text/plain", "é".encode(), "é"),
        ("text/plain; charset=nonsense", "é".encode(), "é"),
        ("text/plain; charset=base64", b"YQ==", "YQ=="),
        ("text/plain; charset=undefined", b"a", "a"),
        ("text/plain", b"\xff", "�"),
    ],
)
def test_charset(server: TestServer, content_type: str, body: bytes, text: str) -> None:
    assert Client().get(route(server, body, content_type)).text == text


@pytest.mark.parametrize("body", [b"{nope", b"\xff\xfe\xfd", b"[" * 100_000])
async def test_bad_json_raises_only_when_decoded(server: TestServer, body: bytes) -> None:
    url = route(server, body, "application/json")
    for r in (Client().get(url), await AsyncClient().get(url)):
        assert r.status_code == 200 and r.content == body
        assert isinstance(r.text, str)
        with pytest.raises(DecodingError):
            r.json()
        with pytest.raises(DecodingError):
            _ = r.data


def test_json_with_bom(server: TestServer) -> None:
    assert Client().get(route(server, b'\xef\xbb\xbf{"a": 1}', "application/json")).json() == {"a": 1}


def test_body_limit_per_client_and_none(server: TestServer) -> None:
    url = route(server, b"x" * 100)
    with pytest.raises(BodyTooLargeError):
        Client(max_body_size=10).get(url)
    assert Client(max_body_size=10).get(url, max_body_size=None).content == b"x" * 100


@pytest.mark.parametrize("kw", [{"response_type": "xml"}, {"response_type": None}, {"max_body_size": -1}])
def test_bad_settings(kw: dict[str, Any]) -> None:
    with pytest.raises(InvalidRequestError):
        Client(**kw)


@pytest.mark.parametrize("size", [0, 256 * 1024 - 1, 256 * 1024, 5 * 1024 * 1024 + 3])
async def test_bytes_of_every_size_arrive_intact(server: TestServer, size: int) -> None:
    # large bodies take a different copy path in the engine
    body = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
    url = route(server, body)
    assert Client().get(url).content == body
    assert (await AsyncClient().get(url)).content == body


async def test_decoding_error_gives_the_response(server: TestServer) -> None:
    url = route(server, b"{nope", "application/json")
    for response in (Client().get(url), await AsyncClient().get(url)):
        for read in (response.json, lambda: response.data):  # noqa: B023  (called within this iteration)
            with pytest.raises(DecodingError) as caught:
                read()
            assert caught.value.response is response and caught.value.request is response.request


def test_response_shows_only_the_contract_names() -> None:
    public = {name for name in dir(Response) if not name.startswith("_")}
    assert public == {
        "status_code", "reason_phrase", "headers", "url", "elapsed", "request", "history", "encoding",
        "content", "text", "data", "json", "raise_for_status", "close", "aclose",
        "iter_bytes", "iter_text", "iter_lines", "aiter_bytes", "aiter_text", "aiter_lines",
    }
