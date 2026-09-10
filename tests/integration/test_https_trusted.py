"""Positive HTTPS: the platform verifier trusts a CA we install via SSL_CERT_FILE (Spike B)."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.tls import tls_server

SCRIPT = "import hyperly,sys; r=hyperly.Client().get(sys.argv[1]); print(r.status_code, r.content.decode())"


@pytest.mark.skipif(sys.platform != "linux", reason="SSL_CERT_FILE is honoured by the Linux verifier only")
def test_trusted_https_succeeds(tmp_path: Path) -> None:
    srv, ca = tls_server(tmp_path)
    try:
        out = subprocess.run(
            [sys.executable, "-c", SCRIPT, srv.url("/hello")],
            env={"SSL_CERT_FILE": str(ca), "PATH": ""},
            capture_output=True, text=True, timeout=30,
        )
    finally:
        srv.stop()
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "200 /hello"
