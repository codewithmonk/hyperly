import builtins

import hyperly
from hyperly import (
    BodyTooLargeError,
    ConnectError,
    DnsError,
    HyperlyError,
    InvalidRequestError,
    TimeoutError,
    TransportError,
)

from tests.conftest import closed_port


def test_hierarchy() -> None:
    for c in (InvalidRequestError, BodyTooLargeError, TransportError, DnsError, ConnectError, TimeoutError):
        assert issubclass(c, HyperlyError)
    for c in (DnsError, ConnectError, TimeoutError):
        assert issubclass(c, TransportError)
    for c in (InvalidRequestError, BodyTooLargeError):
        assert not issubclass(c, TransportError)
    assert issubclass(TimeoutError, builtins.TimeoutError)


def test_client_reusable_after_failures(server) -> None:  # type: ignore[no-untyped-def]
    c = hyperly.Client()
    for url in (f"http://127.0.0.1:{closed_port()}/", "nope"):
        try:
            c.get(url)
        except HyperlyError:
            pass
    assert c.get(server.url("/ok")).content == b"/ok"
