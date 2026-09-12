import socket
import sys
import threading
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


def test_held_route_sends_nothing_until_released() -> None:
    release = threading.Event()
    server = TestServer()
    server.route("/held", Route(body=b"done", hold=release))
    server.start()
    try:
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as s:
            s.sendall(b"GET /held HTTP/1.1\r\n\r\n")
            s.settimeout(0.3)
            try:
                assert s.recv(4096) == b"", "the held route replied early"
                raise AssertionError("connection closed while held")
            except TimeoutError:
                pass
            release.set()
            s.settimeout(5)
            reply = b""
            while not reply.endswith(b"done"):
                reply += s.recv(4096)
        assert reply.startswith(b"HTTP/1.1 200")
    finally:
        release.set()
        server.stop()


def test_close_time_is_recorded_within_50_ms() -> None:
    release = threading.Event()
    server = TestServer()
    server.route("/held", Route(hold=release))
    server.start()
    try:
        s = socket.create_connection(("127.0.0.1", server.port), timeout=5)
        s.sendall(b"GET /held HTTP/1.1\r\n\r\n")
        time.sleep(0.2)
        assert server.closed == []
        closed_at = time.monotonic()
        s.close()
        deadline = time.monotonic() + 2
        while not server.closed and time.monotonic() < deadline:
            time.sleep(0.005)
        assert server.closed, "the close was not recorded"
        assert 0 <= server.closed[0] - closed_at < (0.2 if sys.platform == "darwin" else 0.05)
    finally:
        release.set()
        server.stop()


def test_never_reads_mode_blocks_an_upload_and_keeps_the_connection() -> None:
    server = TestServer(stall="never-reads").start()
    try:
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
            s.setblocking(False)
            sent, chunk = 0, b"x" * 65536
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    sent += s.send(chunk)
                except (BlockingIOError, InterruptedError):
                    break
                if sent > 64 << 20:
                    raise AssertionError("the server kept reading")
            else:
                raise AssertionError("send never blocked")
            time.sleep(0.5)
            assert sent < 32 << 20
            assert server.closed == []  # the server never closes while the client is connected
    finally:
        server.stop()
