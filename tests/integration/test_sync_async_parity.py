"""SC-002: the same scenario gives the same result from both clients."""

from typing import Any

import pytest
from hyperly import AsyncClient, Client, HyperlyError, Response

from tests.support.compressed import SAMPLES
from tests.support.server import Route, TestServer

SCENARIOS: list[tuple[str, str, str, dict[str, Any], dict[str, Any]]] = [
    ("get", "GET", "/json", {}, {}),
    ("post json", "POST", "/echo", {}, {"json": {"a": 1}}),
    ("params and headers", "GET", "/echo", {"params": {"c": 1}, "headers": {"X-C": "c"}}, {"params": {"t": [1, 2]}}),
    ("head", "HEAD", "/json", {}, {}),
    ("empty", "GET", "/empty", {}, {}),
    ("compressed", "GET", "/gzip", {}, {}),
    ("redirect", "POST", "/hop", {}, {"text": "x"}),
    ("redirect off", "GET", "/hop", {}, {"follow_redirects": False}),
    ("status returned", "GET", "/no", {}, {}),
    ("status raised", "GET", "/no", {"validate_status": lambda s: s < 400}, {}),
    ("loop", "GET", "/loop", {}, {}),
    ("too large", "GET", "/json", {"max_body_size": 1}, {}),
    ("truncated", "GET", "/cut", {}, {}),
    ("deadline", "GET", "/silent", {}, {"timeout": 0.2}),
    ("receive", "GET", "/silent", {}, {"receive_timeout": 0.2}),
    ("bad header", "GET", "/json", {}, {"headers": {"X": "a\n"}}),
    ("bad json", "GET", "/badjson", {}, {}),
]


def routes(server: TestServer) -> None:
    kind = ("Content-Type", "application/json")
    server.route("/json", Route(headers=[kind], body=b'{"ok": true}'))
    server.route("/empty", Route(status=204))
    server.route("/gzip", Route(headers=[("Content-Encoding", "gzip")], body=SAMPLES["gzip"]))
    server.route("/hop", Route(status=302, headers=[("Location", "/json")]))
    server.route("/loop", Route(status=307, headers=[("Location", "/loop")]))
    server.route("/no", Route(status=404, body=b"nope"))
    server.route("/cut", Route(body=b"x" * 50, truncate_after=5))
    server.route("/silent", Route(silent=True))
    server.route("/badjson", Route(headers=[kind], body=b"{"))


def describe(outcome: Response | HyperlyError) -> tuple[object, ...]:
    if isinstance(outcome, HyperlyError):
        inner = describe(outcome.response) if outcome.response is not None else None
        return (type(outcome).__name__, outcome.category, outcome.message, outcome.history, inner)
    try:
        data = outcome.data
    except HyperlyError as e:
        data = type(e).__name__
    return (
        outcome.status_code, dict(outcome.headers), outcome.content, data, outcome.url,
        outcome.history, outcome.request.method, outcome.request.url, outcome.request.content,
    )


@pytest.mark.parametrize(("name", "method", "path", "client_kw", "kw"), SCENARIOS, ids=[s[0] for s in SCENARIOS])
async def test_parity(
    server: TestServer, name: str, method: str, path: str, client_kw: dict[str, Any], kw: dict[str, Any]
) -> None:
    routes(server)
    results: list[Response | HyperlyError] = []
    try:
        results.append(Client(base_url=server.base_url, **client_kw).request(method, path, **kw))
    except HyperlyError as e:
        results.append(e)
    try:
        results.append(await AsyncClient(base_url=server.base_url, **client_kw).request(method, path, **kw))
    except HyperlyError as e:
        results.append(e)
    assert describe(results[0]) == describe(results[1])
