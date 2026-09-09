"""HTTPS test server with a certificate issued by a throwaway CA."""

from __future__ import annotations

import ssl
from pathlib import Path

import trustme

from tests.support.server import TestServer


def tls_server(tmp: Path) -> tuple[TestServer, Path]:
    """Return a started HTTPS server for 127.0.0.1 and the path of its CA bundle."""
    ca = trustme.CA()
    cert = ca.issue_cert("127.0.0.1")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    cert.configure_cert(ctx)
    ca_pem = tmp / "ca.pem"
    ca.cert_pem.write_to_path(ca_pem)
    return TestServer(ctx).start(), ca_pem
