from collections.abc import Iterator
from typing import Any

import pytest
from hyperly import AsyncClient, Client, InvalidRequestError

from tests.support.server import Recorded, TestServer

CREDENTIALS = {"Authorization": "Bearer t", "Cookie": "c=1", "Proxy-Authorization": "p", "X-Api-Key": "k"}
DEFAULTS = {**CREDENTIALS, "X-Other": "o"}


@pytest.fixture
def other() -> Iterator[TestServer]:
    s = TestServer().start()
    yield s
    s.stop()


def names(r: Recorded) -> set[str]:
    return {n.lower() for n, _ in r.headers} & {n.lower() for n in DEFAULTS}


async def test_repeated_headers(server: TestServer) -> None:
    Client().get(server.url("/"), headers={"X-A": ["1", "2"]})
    await AsyncClient().get(server.url("/"), headers={"X-A": ["1", "2"]})
    assert [r.get_all("x-a") for r in server.recorded] == [["1", "2"], ["1", "2"]]


@pytest.mark.parametrize(
    "headers",
    [{"bad name": "1"}, {"": "1"}, {"X": "a\r\nY: 1"}, {"X": "a\x00"}, {"X": "€"}, {"X": 1}, {"X": b"1"}, {1: "x"}, ["X"]],
)
def test_bad_headers_never_connect(server: TestServer, headers: Any) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(server.url("/"), headers=headers)
    assert server.connections == 0


async def test_client_credentials_stay_on_the_base_origin(server: TestServer, other: TestServer) -> None:
    kw: dict[str, Any] = {"base_url": server.base_url, "headers": DEFAULTS, "sensitive_headers": ["x-api-key"]}
    client = Client(**kw)
    client.get("/home")
    client.get(other.url("/away"))
    await AsyncClient(**kw).get(other.url("/away"))
    assert names(server.recorded[0]) == {n.lower() for n in DEFAULTS}
    assert [names(r) for r in other.recorded] == [{"x-other"}, {"x-other"}]


def test_request_level_headers_go_where_the_request_goes(server: TestServer, other: TestServer) -> None:
    client = Client(base_url=server.base_url)
    client.get(other.url("/"), headers=CREDENTIALS)
    assert names(other.recorded[0]) == {n.lower() for n in CREDENTIALS}


def test_without_base_url_client_headers_go_everywhere(server: TestServer, other: TestServer) -> None:
    client = Client(headers=DEFAULTS)
    client.get(server.url("/"))
    client.get(other.url("/"))
    assert names(other.recorded[0]) == names(server.recorded[0]) == {n.lower() for n in DEFAULTS}


def test_sensitive_headers_per_request_add_to_the_client_list(server: TestServer, other: TestServer) -> None:
    client = Client(base_url=server.base_url, headers=DEFAULTS, sensitive_headers=["X-Api-Key"])
    client.get(other.url("/"), sensitive_headers=["X-OTHER"])
    assert names(other.recorded[0]) == set()


def test_url_user_info_beats_client_authorization(server: TestServer) -> None:
    Client(headers={"Authorization": "Bearer client"}).get(f"http://u:p@127.0.0.1:{server.port}/")
    assert server.recorded[0].get_all("authorization") == ["Basic dTpw"]


@pytest.mark.parametrize("value", ["X-Api-Key", [1], 5])
def test_bad_sensitive_headers(value: Any) -> None:
    with pytest.raises(InvalidRequestError):
        Client(sensitive_headers=value)
