from hyperly import Client

from tests.support.server import Route, TestServer


def test_302_is_returned_as_is_when_following_is_off(server: TestServer) -> None:
    url = server.route("/old", Route(status=302, headers=[("Location", "/new")]))
    r = Client().get(url, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/new"
    assert server.requests == ["/old"]
