from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    BodyTooLargeError,
    Client,
    InvalidRequestError,
    StatusError,
)

from tests.support.server import Route, TestServer


def url_for(server: TestServer, status: int, body: bytes = b"why") -> str:
    return server.route(f"/{status}", Route(status=status, body=body))


@pytest.mark.parametrize("status", [200, 302, 404, 500])
async def test_nothing_is_raised_by_default(server: TestServer, status: int) -> None:
    url = url_for(server, status)
    assert Client().get(url, follow_redirects=False).status_code == status
    assert (await AsyncClient().get(url, follow_redirects=False)).status_code == status


async def test_rule_decides(server: TestServer) -> None:
    rule = {"validate_status": lambda s: s < 500}
    assert Client(**rule).get(url_for(server, 404)).status_code == 404  # type: ignore[arg-type]
    with pytest.raises(StatusError) as caught:
        Client(**rule).get(url_for(server, 503))  # type: ignore[arg-type]
    e = caught.value
    assert e.response is not None and e.request is not None
    assert (e.response.status_code, e.response.content) == (503, b"why")
    assert (e.category, e.host, e.request.method) == ("status", "127.0.0.1", "GET")
    with pytest.raises(StatusError):
        await AsyncClient(**rule).get(url_for(server, 503))  # type: ignore[arg-type]


def test_request_rule_replaces_or_disables_the_client_rule(server: TestServer) -> None:
    client = Client(validate_status=lambda s: s == 200)
    assert client.get(url_for(server, 404), validate_status=None).status_code == 404
    assert client.get(url_for(server, 404), validate_status=lambda s: s == 404).status_code == 404
    with pytest.raises(StatusError):
        client.get(url_for(server, 200), validate_status=lambda s: False)


@pytest.mark.parametrize("status", [101, 300, 302, 404, 500])
def test_raise_for_status_without_a_rule(server: TestServer, status: int) -> None:
    if status == 101:
        pytest.skip("a 101 switches protocols; it is not a readable response")
    r = Client().get(url_for(server, status), follow_redirects=False)
    with pytest.raises(StatusError) as caught:
        r.raise_for_status()
    assert caught.value.response is r and caught.value.request is r.request


@pytest.mark.parametrize("status", [200, 201, 204, 299])
def test_raise_for_status_accepts_2xx(server: TestServer, status: int) -> None:
    Client().get(url_for(server, status)).raise_for_status()


def test_raise_for_status_follows_the_rule(server: TestServer) -> None:
    Client().get(url_for(server, 404), validate_status=lambda s: s == 404).raise_for_status()


@pytest.mark.parametrize("level", ["client", "request"])
async def test_error_body_can_be_skipped(server: TestServer, level: str) -> None:
    url = server.route("/big", Route(status=500, generated_size=50 * 1024 * 1024))
    rule: Any = lambda s: s < 400
    client_kw: dict[str, Any] = {"validate_status": rule, "receive_error_body": level != "client"}
    kw: dict[str, Any] = {"receive_error_body": False} if level == "request" else {}
    with pytest.raises(StatusError) as sync_caught:
        Client(**client_kw).get(url, **kw)
    with pytest.raises(StatusError) as async_caught:
        await AsyncClient(**client_kw).get(url, **kw)
    for e in (sync_caught.value, async_caught.value):
        assert e.response is not None and e.response.content == b""
    assert server.sent.get("/big", 0) < 40 * 1024 * 1024  # both downloads stopped early


def test_oversized_error_body_still_gives_the_status_error(server: TestServer) -> None:
    url = url_for(server, 500, b"x" * 100)
    with pytest.raises(StatusError) as caught:
        Client(max_body_size=10).get(url, validate_status=lambda s: False)
    assert caught.value.response is not None and caught.value.response.content == b""
    with pytest.raises(BodyTooLargeError):
        Client(max_body_size=10).get(url)


async def test_a_rule_that_raises(server: TestServer) -> None:
    def boom(status: int) -> bool:
        raise LookupError("mine")

    url = url_for(server, 200)
    client = Client(validate_status=boom)
    with pytest.raises(LookupError, match="mine"):
        client.get(url)
    with pytest.raises(LookupError, match="mine"):
        await AsyncClient(validate_status=boom).get(url)
    assert client.get(url, validate_status=None).status_code == 200


@pytest.mark.parametrize("kw", [{"validate_status": 5}, {"receive_error_body": "yes"}, {"receive_error_body": None}])
def test_bad_settings(kw: dict[str, Any]) -> None:
    with pytest.raises(InvalidRequestError):
        Client(**kw)
