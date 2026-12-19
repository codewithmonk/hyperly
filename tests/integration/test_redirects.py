from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    Client,
    DeadlineExceeded,
    InvalidRequestError,
    ReceiveTimeout,
    Redirect,
    RedirectError,
    StatusError,
)

from tests.support.server import Route, TestServer


def hop(server: TestServer, path: str, to: str | None, status: int = 302, **kw: Any) -> str:
    headers: list[tuple[str, bytes | str]] = [] if to is None else [("Location", to)]
    return server.route(path, Route(status=status, headers=headers, **kw))


async def test_follows_and_records_history(server: TestServer) -> None:
    hop(server, "/a", "/b", 301, body=b"moved")
    hop(server, "/b", server.url("/c?x=1"), 307)
    server.route("/c", Route(body=b"end"))
    for r in (Client().get(server.url("/a")), await AsyncClient().get(server.url("/a"))):
        assert (r.status_code, r.content, r.url) == (200, b"end", server.url("/c?x=1"))
        assert r.history == (
            Redirect(301, server.url("/a"), server.url("/b")),
            Redirect(307, server.url("/b"), server.url("/c?x=1")),
        )
        assert (r.request.method, r.request.url) == ("GET", server.url("/a"))  # what was asked for


@pytest.mark.parametrize("level", ["client", "request"])
async def test_disabled(server: TestServer, level: str) -> None:
    url = hop(server, "/a", "/b")
    r = Client(follow_redirects=False).get(url) if level == "client" else Client().get(url, follow_redirects=False)
    assert (r.status_code, r.headers["location"], r.history) == (302, "/b", ())
    assert server.requests == ["/a"]


@pytest.mark.parametrize(("maximum", "requests"), [(0, 1), (2, 3), (5, 6)])
async def test_maximum_and_loop(server: TestServer, maximum: int, requests: int) -> None:
    url = hop(server, "/loop", "/loop")
    with pytest.raises(RedirectError) as caught:
        Client(max_redirects=maximum).get(url)
    e = caught.value
    assert len(server.requests) == requests and len(e.history) == requests
    assert (e.category, e.host) == ("redirect", "127.0.0.1")
    assert e.request is not None and e.request.url == url
    with pytest.raises(RedirectError):
        await AsyncClient().get(url, max_redirects=maximum)


@pytest.mark.parametrize("location", [None, "", "http://[bad", "ftp://h/x", "javascript:alert(1)", "http://"])
def test_unusable_location(server: TestServer, location: str | None) -> None:
    url = hop(server, "/a", location)
    if location == "":  # an empty reference is the same URL again: a loop
        location = None
    with pytest.raises(RedirectError):
        Client().get(url)


@pytest.mark.parametrize("status", [300, 304])
def test_other_3xx_are_returned(server: TestServer, status: int) -> None:
    url = hop(server, "/a", "/b", status)
    assert Client().get(url).status_code == status


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
def test_method_and_body(server: TestServer, status: int, method: str) -> None:
    hop(server, "/a", "/b", status)
    has_body = method not in ("GET", "HEAD")
    Client().request(
        method, server.url("/a"), text="payload" if has_body else None, headers={"Content-Language": "en"}
    )
    final = server.recorded[-1]
    to_get = (status == 303 and method != "HEAD") or (status in (301, 302) and method == "POST")
    kept = has_body and not (status == 303 or to_get)
    assert final.path == "/b"
    assert final.method == ("GET" if to_get else method)
    assert final.body == (b"payload" if kept else b"")
    assert bool(final.get_all("content-type")) == kept
    if to_get or status == 303:
        assert final.get_all("content-language") == []


async def test_status_rule_sees_only_the_final_response(server: TestServer) -> None:
    hop(server, "/a", "/b")
    seen: list[int] = []

    def rule(status: int) -> bool:
        seen.append(status)
        return status == 200

    Client(validate_status=rule).get(server.url("/a"))
    assert seen == [200]
    server.route("/b", Route(status=404))
    with pytest.raises(StatusError) as caught:
        await AsyncClient(validate_status=rule).get(server.url("/a"))
    assert caught.value.response is not None and len(caught.value.response.history) == 1


def test_limits_restart_each_hop_under_one_deadline(server: TestServer) -> None:
    for i in range(3):
        hop(server, f"/{i}", f"/{i + 1}", delay=0.2)
    assert Client().get(server.url("/0"), receive_timeout=0.5).status_code == 200
    with pytest.raises(DeadlineExceeded):
        Client().get(server.url("/0"), timeout=0.5)
    with pytest.raises(ReceiveTimeout):
        Client().get(server.url("/0"), receive_timeout=0.1)


def test_large_intermediate_body_is_not_downloaded(server: TestServer) -> None:
    server.route("/a", Route(status=302, headers=[("Location", "/b")], generated_size=50 * 1024 * 1024))
    assert Client().get(server.url("/a")).status_code == 200
    assert server.sent.get("/a", 0) < 40 * 1024 * 1024


@pytest.mark.parametrize("kw", [{"max_redirects": -1}, {"max_redirects": 1.5}, {"follow_redirects": 1},
                                {"allow_https_downgrade": None}, {"allow_cross_origin_auth": "no"}])
def test_bad_settings(kw: dict[str, Any]) -> None:
    with pytest.raises(InvalidRequestError):
        Client(**kw)
