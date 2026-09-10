from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    Client,
    ConnectError,
    DnsError,
    HyperlyError,
    InvalidRequestError,
    StatusError,
    TlsError,
    TransportError,
)

from tests.conftest import closed_port
from tests.support.server import Route, TestServer
from tests.support.tls import tls_server

SECRETS = ["s3cretpw", "s3crettoken", "s3cretquery", "s3cretheader"]
URL = "{scheme}://user:s3cretpw@{host}/path?token=s3cretquery"
KW: dict[str, Any] = {"headers": {"Authorization": "Bearer s3crettoken", "X-K": "s3cretheader"}}


def assert_clean(e: HyperlyError) -> None:
    text = " ".join([str(e), repr(e), e.message, repr(e.request), repr(e.response)])
    assert not any(secret in text for secret in SECRETS), text


async def raised(url: str, expected: type[HyperlyError], **kw: Any) -> list[HyperlyError]:
    errors = []
    with pytest.raises(expected) as sync_caught:
        Client().get(url, **KW, **kw)
    errors.append(sync_caught.value)
    with pytest.raises(expected) as async_caught:
        await AsyncClient().get(url, **KW, **kw)
    errors.append(async_caught.value)
    for e in errors:
        assert type(e) is expected
        assert_clean(e)
    return errors


def check_request(e: HyperlyError) -> None:
    assert e.request is not None and e.request.method == "GET"
    assert "s3cretpw" not in e.request.url and e.request.url.endswith("?token=s3cretquery")
    assert e.response is None


async def test_dns() -> None:
    for e in await raised(URL.format(scheme="http", host="nope.invalid"), DnsError):
        assert isinstance(e, TransportError) and e.host == "nope.invalid"
        check_request(e)


async def test_connection_refused() -> None:
    for e in await raised(URL.format(scheme="http", host=f"127.0.0.1:{closed_port()}"), ConnectError):
        assert isinstance(e, TransportError) and e.category == "connect"
        check_request(e)


async def test_untrusted_certificate(tmp_path: Path) -> None:
    server, _ = tls_server(tmp_path)
    try:
        errors = await raised(URL.format(scheme="https", host=f"127.0.0.1:{server.port}"), TlsError)
    finally:
        server.stop()
    for e in errors:
        assert isinstance(e, ConnectError) and isinstance(e, TransportError)
        assert e.category == "tls"
        check_request(e)


@pytest.mark.parametrize(
    "call",
    [
        lambda: Client().get("http://[bad?token=s3cretquery"),
        lambda: Client().get("http://127.0.0.1:1/", headers={"X": "s3cretheader\r\n"}),
        lambda: Client().get("http://127.0.0.1:1/", headers={"X": "s3cretheader€"}),
        lambda: Client().get("http://127.0.0.1:1/", params={"q": object()}),
        lambda: Client().post("http://127.0.0.1:1/", json={"s3crettoken": object()}),
    ],
)
def test_bad_argument(call: Callable[[], object]) -> None:
    with pytest.raises(InvalidRequestError) as caught:
        call()
    assert_clean(caught.value)
    assert caught.value.response is None


async def test_status(server: TestServer) -> None:
    server.route("/path", Route(status=401, body=b"no"))
    url = URL.format(scheme="http", host=f"127.0.0.1:{server.port}")
    for e in await raised(url, StatusError, validate_status=lambda s: s < 400):
        assert not isinstance(e, TransportError)
        assert e.response is not None and e.response.status_code == 401
        assert e.response.request.headers["x-k"] == "s3cretheader"  # readable on purpose, never printed
