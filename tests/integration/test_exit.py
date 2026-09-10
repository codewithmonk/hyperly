import subprocess
import sys

from tests.support.server import TestServer


def test_process_exits_promptly_after_a_request(server: TestServer) -> None:
    code = f"import hyperly; hyperly.Client().get({server.url('/')!r})"
    r = subprocess.run([sys.executable, "-c", code], timeout=2, capture_output=True)
    assert r.returncode == 0, r.stderr
