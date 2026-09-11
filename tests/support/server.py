"""Scripted loopback HTTP server for tests. Raw sockets; one request per connection unless `keep_alive`."""

from __future__ import annotations

import select
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field

CHUNK = 64 * 1024


@dataclass
class Route:
    status: int = 200
    headers: list[tuple[str, bytes | str]] = field(default_factory=list)
    body: bytes = b""
    delay: float = 0.0  # seconds before the status line
    silent: bool = False  # accept, then send nothing
    truncate_after: int | None = None  # declare len(body), send this many bytes, close
    declared_length: int | None = None  # override Content-Length (larger than sent)
    generated_size: int | None = None  # body of this many bytes, generated on the fly
    hang: bool = False  # after the (partial) body, keep the connection open and send nothing
    trickle: float = 0.0  # seconds between body bytes
    drop_after: bool = False  # close a kept-alive connection after replying, without announcing it
    hold: threading.Event | None = None  # read the request, send nothing until this is set, then reply


@dataclass
class Recorded:
    method: str
    path: str  # including the query
    headers: list[tuple[str, str]]
    body: bytes

    def get_all(self, name: str) -> list[str]:
        return [v for n, v in self.headers if n.lower() == name.lower()]


class TestServer:
    __test__ = False

    def __init__(
        self, ssl_context: ssl.SSLContext | None = None, keep_alive: bool = False, stall: str | None = None
    ) -> None:
        """`stall`: "handshake" never answers anything (so TLS cannot complete), "upload" stops after the
        request head, "early" replies after the head without reading the body, "never-reads" accepts
        and then never reads or closes (small receive buffer, so an upload soon blocks)."""
        self.stall = stall
        self.routes: dict[str, Route] = {}
        self.requests: list[str] = []
        self.recorded: list[Recorded] = []
        self.keep_alive = keep_alive
        self.connections = 0
        self.active = 0  # requests received and not yet answered
        self.peak = 0
        self.sent: dict[str, int] = {}  # body bytes written per path
        self.closed: list[float] = []  # time.monotonic() at which the server saw a client close (plain HTTP)
        self._ssl = ssl_context
        self._stop = threading.Event()
        self._sock = socket.socket()
        if stall == "never-reads":
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)  # before listen: accepted sockets inherit it
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(128)
        self.port: int = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._lock = threading.Lock()

    @property
    def base_url(self) -> str:
        return f"{'https' if self._ssl else 'http'}://127.0.0.1:{self.port}"

    def url(self, path: str = "/") -> str:
        return self.base_url + path

    def route(self, path: str, route: Route) -> str:
        self.routes[path] = route
        return self.url(path)

    def start(self) -> TestServer:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.shutdown(socket.SHUT_RDWR)  # wakes the blocked accept()
        except OSError:
            pass
        self._sock.close()
        self._thread.join(timeout=2)

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            with self._lock:
                self.connections += 1
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        try:
            if self._ssl:
                conn = self._ssl.wrap_socket(conn, server_side=True)
            conn.settimeout(30)
            if self.stall == "handshake":
                self._stop.wait(30)
                return
            if self.stall == "never-reads":
                self._stop.wait()
                return
            if self.stall in ("upload", "early"):
                head = conn.recv(1024)
                if self.stall == "early":
                    conn.sendall(b"HTTP/1.1 413 Too Large\r\nContent-Length: 4\r\n\r\nfull")
                self.requests.append(head.split(b" ", 2)[1].decode())
                self._stop.wait(30)
                return
            buffered = b""
            while True:
                request, buffered = self._read(conn, buffered)
                if request is None:
                    return
                path = request.path
                self.requests.append(path)
                self.recorded.append(request)
                r = self.routes.get(path.split("?")[0]) or Route(body=path.encode())
                if r.silent:
                    if not conn.recv(1):  # returns as soon as the client hangs up
                        self._note_close()
                    return
                if r.hold is not None and not self._hold(conn, r.hold):
                    return
                with self._lock:
                    self.active += 1
                    self.peak = max(self.peak, self.active)
                try:
                    if r.delay:
                        time.sleep(r.delay)
                finally:
                    with self._lock:
                        self.active -= 1  # before replying: the client may free its slot at once
                self._respond(conn, request, r)
                if not self.keep_alive or r.drop_after or r.truncate_after is not None or r.declared_length is not None:
                    return
        except (ConnectionResetError, ConnectionAbortedError):
            self._note_close()
        except (OSError, ssl.SSLError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _note_close(self) -> None:
        with self._lock:
            self.closed.append(time.monotonic())

    def _hold(self, conn: socket.socket, release: threading.Event) -> bool:
        """Wait for `release`, sending nothing. False if the client hung up first (recorded in `closed`,
        within about 10 ms). Over TLS a hang-up cannot be peeked at, so it is not detected there."""
        give_up = time.monotonic() + 60
        while not release.wait(0.01):
            if self._stop.is_set() or time.monotonic() > give_up:
                return False
            if isinstance(conn, ssl.SSLSocket):
                continue
            try:
                if select.select([conn], [], [], 0)[0] and not conn.recv(1, socket.MSG_PEEK):
                    self._note_close()
                    return False
            except (ConnectionResetError, ConnectionAbortedError):
                self._note_close()
                return False
        return True

    def _read(self, conn: socket.socket, data: bytes) -> tuple[Recorded | None, bytes]:
        """One request from `data` plus the socket; (None, b"") if the client hung up."""
        while b"\r\n\r\n" not in data:
            part = conn.recv(4096)
            if not part:
                self._note_close()
                return None, b""
            data += part
        head, data = data.split(b"\r\n\r\n", 1)
        first, *lines = head.decode("latin-1").split("\r\n")
        method, path, _ = first.split(" ", 2)
        headers = [(n, v.strip()) for n, _, v in (line.partition(":") for line in lines)]
        length = next((int(v) for n, v in headers if n.lower() == "content-length"), 0)
        while len(data) < length:
            part = conn.recv(CHUNK)
            if not part:
                return None, b""
            data += part
        return Recorded(method, path, headers, data[:length]), data[length:]

    def _respond(self, conn: socket.socket, request: Recorded, r: Route) -> None:
        path = request.path
        body = r.body
        length = len(body) if r.generated_size is None else r.generated_size
        if r.declared_length is not None:
            length = r.declared_length
        head = f"HTTP/1.1 {r.status} X\r\n".encode()
        names = {n.lower() for n, _ in r.headers}
        for name, value in r.headers:
            v = value if isinstance(value, bytes) else value.encode()
            head += name.encode() + b": " + v + b"\r\n"
        if "content-length" not in names and r.status not in (204, 304):
            head += f"Content-Length: {length}\r\n".encode()
        head += b"\r\n" if self.keep_alive else b"Connection: close\r\n\r\n"
        conn.sendall(head)
        if r.status in (204, 205, 304) or request.method == "HEAD":
            return
        if r.generated_size is not None:
            remaining = r.generated_size
            block = b"x" * CHUNK
            while remaining > 0:
                piece = block[: min(CHUNK, remaining)]
                conn.sendall(piece)
                remaining -= len(piece)
                self.sent[path] = self.sent.get(path, 0) + len(piece)
            return
        if r.truncate_after is not None:
            body = body[: r.truncate_after]
        if r.trickle:
            for i in range(len(body)):
                conn.sendall(body[i : i + 1])
                time.sleep(r.trickle)
        else:
            conn.sendall(body)
        self.sent[path] = self.sent.get(path, 0) + len(body)
        if r.hang and not conn.recv(1):  # returns as soon as the client hangs up
            self._note_close()
