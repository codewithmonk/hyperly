import asyncio
from typing import Any

import pytest
from hyperly import AsyncClient, Client

from tests.support.server import TestServer


@pytest.mark.parametrize(
    ("client", "request_", "name", "expected"),
    [
        ({"X-A": "c"}, None, "x-a", ["c"]),
        (None, {"X-A": "r"}, "x-a", ["r"]),
        ({"X-A": "c"}, {"x-a": "r"}, "x-a", ["r"]),
        ({"X-A": ["1", "2"]}, {"X-A": "r"}, "x-a", ["r"]),
        ({"X-A": "c"}, {"X-A": ["1", "2"]}, "x-a", ["1", "2"]),
        ({"X-A": "c"}, {"x-A": None}, "x-a", []),
        ({"Content-Type": "c/c"}, None, "content-type", ["c/c"]),
        ({"Content-Type": "c/c"}, {"content-type": "r/r"}, "content-type", ["r/r"]),
    ],
)
def test_header_merge(server: TestServer, client: Any, request_: Any, name: str, expected: list[str]) -> None:
    Client(headers=client).post(server.url("/"), headers=request_, text="x" if name == "content-type" else None)
    assert server.recorded[0].get_all(name) == expected


@pytest.mark.parametrize(
    ("client", "url", "request_", "query"),
    [
        ({"a": 1}, "/p", None, "a=1"),
        (None, "/p", {"a": 1}, "a=1"),
        ({"a": 1}, "/p", {"b": 2}, "a=1&b=2"),
        ({"a": 1}, "/p", {"a": 2}, "a=2"),
        ({"a": [1, 2]}, "/p", {"a": 3}, "a=3"),
        ({"a": 1}, "/p", {"a": None}, ""),
        ({"a": 1}, "/p", {"a": []}, ""),
        ({"a": 1}, "/p?a=url", None, "a=url"),
        ({"a": 1}, "/p?a=url", {"a": 3}, "a=3"),
        (None, "/p?a=url&b=%20x", {"a": 3}, "b=%20x&a=3"),
        (None, "/p?a=url&b=1", {"a": None}, "b=1"),
        ({"c": 0}, "/p?a=url", {"d": 4}, "c=0&a=url&d=4"),
        ({"f": {"x": 1}}, "/p?f%5By%5D=2", None, "f%5By%5D=2"),
        (None, "/p?f[y]=2&g=1", {"f": {"x": 1}}, "g=1&f%5Bx%5D=1"),
    ],
)
def test_param_merge(server: TestServer, client: Any, url: str, request_: Any, query: str) -> None:
    Client(base_url=server.base_url, params=client).get(url, params=request_)
    assert server.requests == ["/p" + (f"?{query}" if query else "")]


def test_untouched_url_without_params(server: TestServer) -> None:
    Client().get(server.url("/p?b=2&a=%41+z&flag"))
    assert server.requests == ["/p?b=2&a=%41+z&flag"]


async def test_concurrent_requests_leave_defaults_alone(server: TestServer) -> None:
    headers: dict[str, str] = {"X-Base": "b"}
    params: dict[str, Any] = {"base": ["1"]}
    client = AsyncClient(base_url=server.base_url, headers=headers, params=params)
    headers["X-Base"] = "changed"
    params["base"].append("changed")
    await asyncio.gather(*[client.get(f"/{i}", headers={"X-I": str(i)}, params={"i": i}) for i in range(40)])
    await client.get("/after")
    for r in server.recorded[:-1]:
        i = r.path.split("?")[0][1:]
        assert r.path == f"/{i}?base=1&i={i}"
        assert r.get_all("x-i") == [i] and r.get_all("x-base") == ["b"]
    assert server.recorded[-1].path == "/after?base=1"
    assert server.recorded[-1].get_all("x-i") == []
