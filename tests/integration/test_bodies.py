from typing import Any

import pytest
from hyperly import AsyncClient, Client, EncodingError, InvalidRequestError

from tests.support.server import TestServer

CASES: list[tuple[dict[str, Any], bytes, str]] = [
    ({"content": b"\x00\xff"}, b"\x00\xff", "application/octet-stream"),
    ({"content": bytearray(b"ab")}, b"ab", "application/octet-stream"),
    ({"text": "héllo"}, "héllo".encode(), "text/plain; charset=utf-8"),
    ({"json": {"a": [1, True, None], "n": "é"}}, '{"a":[1,true,null],"n":"é"}'.encode(), "application/json"),
    ({"json": None}, b"null", "application/json"),
    ({"data": {"a": "x y&z", "n": 2}}, b"a=x+y%26z&n=2", "application/x-www-form-urlencoded"),
]


@pytest.mark.parametrize(("kw", "body", "content_type"), CASES)
async def test_body_kinds(server: TestServer, kw: dict[str, Any], body: bytes, content_type: str) -> None:
    Client().post(server.url("/"), **kw)
    await AsyncClient().post(server.url("/"), **kw)
    assert len(server.recorded) == 2
    for seen in server.recorded:
        assert seen.body == body
        assert seen.get_all("content-type") == [content_type]
        assert seen.get_all("content-length") == [str(len(body))]


def test_explicit_content_type_wins(server: TestServer) -> None:
    Client().post(server.url("/"), json={}, headers={"content-TYPE": "application/vnd+json"})
    assert server.recorded[0].get_all("content-type") == ["application/vnd+json"]


def test_no_body_no_content_type(server: TestServer) -> None:
    Client().post(server.url("/"))
    assert server.recorded[0].get_all("content-type") == []


def test_body_with_get_is_sent(server: TestServer) -> None:
    Client().request("GET", server.url("/"), text="q")
    assert server.recorded[0].body == b"q"


@pytest.mark.parametrize(
    "kw",
    [
        {"content": b"a", "text": "b"},
        {"json": 1, "data": {}},
        {"content": "not bytes"},
        {"text": b"not str"},
        {"data": ["not", "a", "mapping"]},
    ],
)
async def test_refused_before_sending(server: TestServer, kw: dict[str, Any]) -> None:
    with pytest.raises(InvalidRequestError):
        Client().post(server.url("/"), **kw)
    with pytest.raises(InvalidRequestError):
        await AsyncClient().post(server.url("/"), **kw)
    assert server.connections == 0


@pytest.mark.parametrize("value", [object(), float("nan"), {1, 2}, "\ud800"])
def test_unencodable_json(server: TestServer, value: object) -> None:
    with pytest.raises(EncodingError):
        Client().post(server.url("/"), json=value)
    assert server.connections == 0
