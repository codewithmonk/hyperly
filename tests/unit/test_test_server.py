import socket

from tests.support.server import TestServer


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
