import socket
import time

from tests.support.server import Route, TestServer


def test_keep_alive_records_two_posts_on_one_socket() -> None:
    server = TestServer(keep_alive=True).start()
    try:
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as s:
            for body in (b"one", b"second"):
                s.sendall(b"POST /p?q=1 HTTP/1.1\r\nX-A: 1\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
                reply = b""
                while not reply.endswith(b"/p?q=1"):
                    reply += s.recv(4096)
        assert server.connections == 1
        assert [(r.method, r.path, r.body) for r in server.recorded] == [
            ("POST", "/p?q=1", b"one"), ("POST", "/p?q=1", b"second")]
        assert server.recorded[0].get_all("x-a") == ["1"]
    finally:
        server.stop()


def _exchange(server: TestServer, request: bytes, wait: float = 0.3) -> bytes:
    got = b""
    with socket.create_connection(("127.0.0.1", server.port), timeout=wait) as s:
        s.sendall(request)
        try:
            while part := s.recv(4096):
                got += part
        except TimeoutError:
            pass
    return got


def test_stall_modes() -> None:
    head = b"POST /p HTTP/1.1\r\nContent-Length: 10\r\n\r\n"
    for stall, expected in (("handshake", b""), ("upload", b""), ("early", b"413")):
        server = TestServer(stall=stall).start()
        try:
            assert (expected in _exchange(server, head)) and (bool(expected) or _exchange(server, head) == b"")
        finally:
            server.stop()


def test_hang_and_trickle() -> None:
    server = TestServer().start()
    try:
        server.route("/hang", Route(body=b"ab", declared_length=10, hang=True))
        server.route("/trickle", Route(body=b"abc", trickle=0.05))
        assert _exchange(server, b"GET /hang HTTP/1.1\r\n\r\n").endswith(b"ab")
        started = time.monotonic()
        assert _exchange(server, b"GET /trickle HTTP/1.1\r\n\r\n").endswith(b"abc")
        assert time.monotonic() - started >= 0.15
    finally:
        server.stop()
