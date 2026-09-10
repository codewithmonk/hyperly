from hyperly import Client

from tests.support.server import Route, TestServer


def test_get_returns_status_headers_and_exact_body(server: TestServer) -> None:
    body = bytes(range(256))
    url = server.route(
        "/bin", Route(headers=[("X-Raw", b"caf\xe9"), ("Content-Type", "application/x-test")], body=body)
    )
    r = Client().get(url)
    assert r.status_code == 200
    assert r.content == body
    assert r.headers["CONTENT-TYPE"] == "application/x-test"
    assert r.headers["x-raw"] == "caf\xe9"
