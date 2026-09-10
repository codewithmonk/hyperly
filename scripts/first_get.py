"""One GET against a local server with the installed hyperly: the end point of SC-001's clock."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import hyperly


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


server = HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
response = hyperly.Client().get(f"http://127.0.0.1:{server.server_port}/", timeout=10)
assert (response.status_code, response.content) == (200, b"ok"), response
print("first GET ok from", hyperly.__file__)
server.shutdown()
