import pytest
from hyperly import Client

from tests.support.server import Route, TestServer


@pytest.mark.parametrize(
    "name,status", [("204", 204), ("205", 205), ("304", 304), ("zero_length_200", 200)]
)
def test_empty_body(server: TestServer, name: str, status: int) -> None:
    url = server.route("/e", Route(status=status))
    assert Client().get(url).content == b""
