from typing import Any
from urllib.parse import unquote_plus

import pytest
from hyperly import AsyncClient, Client, EncodingError, InvalidRequestError

from tests.support.server import TestServer


def sent(server: TestServer, params: Any, style: str = "repeat") -> str:
    Client().get(server.url("/p"), params=params, list_style=style)
    return unquote_plus(server.requests[-1].partition("?")[2])


@pytest.mark.parametrize(
    ("params", "style", "query"),
    [
        ({"q": "python", "page": 2, "r": 1.5}, "repeat", "q=python&page=2&r=1.5"),
        ({"a": True, "b": False}, "repeat", "a=true&b=false"),
        ({"a": None, "b": 1}, "repeat", "b=1"),
        ({"t": ["x", "y"]}, "repeat", "t=x&t=y"),
        ({"t": ("x", "y")}, "brackets", "t[]=x&t[]=y"),
        ({"t": ["x", "y"]}, "indices", "t[0]=x&t[1]=y"),
        ({"t": []}, "indices", ""),
        ({"t": [None, "y", None, "z"]}, "indices", "t[0]=y&t[1]=z"),
        ({"f": {"name": "x", "n": None, "d": {"e": 1}}}, "repeat", "f[name]=x&f[d][e]=1"),
        ({"f": {"t": [1, 2]}}, "brackets", "f[t][]=1&f[t][]=2"),
        ({"t": [{"a": 1}]}, "indices", "t[0][a]=1"),
    ],
)
def test_serialization(server: TestServer, params: Any, style: str, query: str) -> None:
    assert sent(server, params, style) == query


def test_percent_encoding(server: TestServer) -> None:
    Client().get(server.url("/p"), params={"a b&=": "é ?#&=+/"})
    assert server.requests == ["/p?a+b%26%3D=%C3%A9+%3F%23%26%3D%2B%2F"]


def test_client_list_style_and_override(server: TestServer) -> None:
    client = Client(list_style="brackets", params={"t": [1]})
    client.get(server.url("/a"))
    client.get(server.url("/b"), list_style="repeat")
    assert [unquote_plus(r) for r in server.requests] == ["/a?t[]=1", "/b?t=1"]


def test_form_uses_the_same_rules(server: TestServer) -> None:
    Client().post(server.url("/"), data={"a": True, "b": None, "t": [1, 2], "f": {"n": "x"}}, list_style="brackets")
    assert unquote_plus(server.recorded[0].body.decode()) == "a=true&t[]=1&t[]=2&f[n]=x"


@pytest.mark.parametrize("params", [{"a": b"x"}, {"a": {1}}, {"a": object()}, {1: "x"}, [("a", "b")], {"a": [b"x"]}])
async def test_unsupported_params(server: TestServer, params: Any) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(server.url("/"), params=params)
    with pytest.raises(InvalidRequestError):
        AsyncClient(params=params) if isinstance(params, dict) else await AsyncClient().get(
            server.url("/"), params=params
        )
    assert server.connections == 0


def test_unsupported_form_value(server: TestServer) -> None:
    with pytest.raises(EncodingError):
        Client().post(server.url("/"), data={"a": object()})
    assert server.connections == 0


@pytest.mark.parametrize("style", ["csv", "", None])
def test_bad_list_style(style: Any) -> None:
    if style is not None:
        with pytest.raises(InvalidRequestError):
            Client(list_style=style)
