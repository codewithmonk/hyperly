import base64

import pytest
from hyperly import AsyncClient, Client, InvalidRequestError

from tests.support.server import TestServer


@pytest.mark.parametrize(
    ("base", "url", "path"),
    [
        ("/api", "users", "/api/users"),
        ("/api", "/users", "/api/users"),
        ("/api/", "/users", "/api/users"),
        ("/api/", "users/", "/api/users/"),
        ("", "users", "/users"),
        ("/api", "", "/api"),
        ("/api", "?q=1", "/api?q=1"),
        ("/api", "users?q=1&q=2", "/api/users?q=1&q=2"),
        ("/api", "items:batch", "/api/items:batch"),
    ],
)
def test_join(server: TestServer, base: str, url: str, path: str) -> None:
    Client(base_url=server.base_url + base).get(url)
    assert server.requests == [path]


async def test_absolute_url_ignores_base(server: TestServer) -> None:
    other = "http://127.0.0.1:1/api"  # closed port: reaching it would fail
    Client(base_url=other).get(server.url("/abs"))
    await AsyncClient(base_url=other).get(server.url("/abs"))
    assert server.requests == ["/abs", "/abs"]


def test_double_slash_names_another_host(server: TestServer) -> None:
    Client(base_url="http://127.0.0.1:1/api").get(f"//127.0.0.1:{server.port}/other")
    assert server.requests == ["/other"]
    with pytest.raises(InvalidRequestError):
        Client().get("//host/x")


@pytest.mark.parametrize("url", ["users", "/users", ""])
def test_relative_without_base(url: str) -> None:
    with pytest.raises(InvalidRequestError):
        Client().get(url)


@pytest.mark.parametrize(
    "base", ["api", "ftp://h/", "http://", "http://h/?q=1", "http://h/#f", "//h/", 5, "http://[bad"]
)
def test_bad_base_url(base: object) -> None:
    for cls in (Client, AsyncClient):
        with pytest.raises(InvalidRequestError):
            cls(base_url=base)  # type: ignore[arg-type]


def test_user_info_becomes_authorization(server: TestServer) -> None:
    Client().get(f"http://al:s3cret@127.0.0.1:{server.port}/a")
    Client().get(f"http://al:s3cret@127.0.0.1:{server.port}/b", headers={"Authorization": "Bearer t"})
    first, second = server.recorded
    assert first.path == "/a"
    assert first.get_all("authorization") == ["Basic " + base64.b64encode(b"al:s3cret").decode()]
    assert second.get_all("authorization") == ["Bearer t"]
