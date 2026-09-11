"""A small HTTP/2 server over TLS for tests: "/fast" answers at once, "/slow" after a delay, "/hold" never answers.
Records the connections it accepted and the streams the client reset."""

from __future__ import annotations

import socket
import ssl
import threading
import time

import h2.config
import h2.connection
import h2.events

SLOW = 0.8  # seconds before "/slow" answers


class H2Server:
    def __init__(self, ctx: ssl.SSLContext) -> None:
        ctx.set_alpn_protocols(["h2"])
        self._ctx = ctx
        self._stop = threading.Event()
        self._sock = socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(16)
        self.port: int = self._sock.getsockname()[1]
        self.connections = 0
        self.resets: list[int] = []
        self.answered: list[str] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def url(self, path: str = "/") -> str:
        return f"https://127.0.0.1:{self.port}{path}"

    def stop(self) -> None:
        self._stop.set()
        self._sock.close()

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, raw: socket.socket) -> None:
        try:
            conn = self._ctx.wrap_socket(raw, server_side=True)
            conn.settimeout(0.05)
            h2c = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=False))
            h2c.initiate_connection()
            conn.sendall(h2c.data_to_send())
            due: list[tuple[float, int, str]] = []
            while not self._stop.is_set():
                try:
                    data = conn.recv(65535)
                    if not data:
                        return
                    for event in h2c.receive_data(data):
                        if isinstance(event, h2.events.RequestReceived):
                            path = dict(event.headers)[b":path"].decode()
                            if path in ("/slow", "/fast"):
                                delay = SLOW if path == "/slow" else 0
                                due.append((time.monotonic() + delay, event.stream_id, path))
                        elif isinstance(event, h2.events.StreamReset):
                            self.resets.append(event.stream_id)
                            due = [d for d in due if d[1] != event.stream_id]
                        elif isinstance(event, h2.events.ConnectionTerminated):
                            return
                except TimeoutError:
                    pass
                now = time.monotonic()
                for item in [d for d in due if d[0] <= now]:
                    due.remove(item)
                    h2c.send_headers(item[1], [(":status", "200"), ("content-length", "2")])
                    h2c.send_data(item[1], b"ok", end_stream=True)
                    self.answered.append(item[2])
                conn.sendall(h2c.data_to_send())
        except (OSError, ssl.SSLError, h2.exceptions.ProtocolError):
            pass
