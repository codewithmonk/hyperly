import builtins
import time

import pytest
from hyperly import AsyncClient, Client, TimeoutError, TransportError

from tests.support.server import Route, TestServer


def test_sync(server: TestServer) -> None:
    url = server.route("/s", Route(silent=True))
    t = time.monotonic()
    with pytest.raises(TimeoutError) as ei:
        Client().get(url, timeout=0.5)
    assert 0.4 <= time.monotonic() - t <= 2
    assert isinstance(ei.value, builtins.TimeoutError) and isinstance(ei.value, TransportError)


async def test_async(server: TestServer) -> None:
    url = server.route("/s", Route(silent=True))
    t = time.monotonic()
    with pytest.raises(TimeoutError):
        await AsyncClient().get(url, timeout=0.5)
    assert 0.4 <= time.monotonic() - t <= 2
