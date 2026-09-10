"""Addendum A-11: what each accessor returns for an empty body (spec FR-018)."""

import pytest
from hyperly import AsyncClient, Client, Response

from tests.support.server import Route, TestServer

JSON = ("Content-Type", "application/json")
CASES = [
    ("GET", Route(status=204, headers=[JSON])),
    ("GET", Route(status=205, headers=[JSON])),
    ("GET", Route(status=304, headers=[JSON])),
    ("HEAD", Route(headers=[JSON], body=b"ignored")),
    ("GET", Route(headers=[JSON])),
    ("GET", Route(headers=[JSON, ("Content-Encoding", "gzip")])),
    ("HEAD", Route(headers=[JSON, ("Content-Encoding", "gzip")], body=b"ignored")),
]


def check(r: Response, response_type: str) -> None:
    assert (r.content, r.text, r.json()) == (b"", "", None)
    assert r.data == {"json": None, "text": "", "bytes": b""}[response_type]


@pytest.mark.parametrize(("method", "route"), CASES)
@pytest.mark.parametrize("response_type", ["json", "text", "bytes"])
async def test_a11_empty_bodies(server: TestServer, method: str, route: Route, response_type: str) -> None:
    url = server.route("/e", route)
    check(Client().request(method, url, response_type=response_type), response_type)
    check(await AsyncClient().request(method, url, response_type=response_type), response_type)
