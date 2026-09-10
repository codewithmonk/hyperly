import pytest
from hyperly import Client

from tests.support.server import Route, TestServer


@pytest.mark.parametrize("status", [404, 500])
def test_non_2xx_is_returned_not_raised(server: TestServer, status: int) -> None:
    url = server.route("/s", Route(status=status, body=b"nope"))
    r = Client().get(url)
    assert (r.status_code, r.content) == (status, b"nope")
