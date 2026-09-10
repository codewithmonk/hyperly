from pathlib import Path

import pytest
from hyperly import AsyncClient, Client, TransportError

from tests.support.tls import tls_server


def test_sync(tmp_path: Path) -> None:
    srv, _ = tls_server(tmp_path)
    try:
        with pytest.raises(TransportError):
            Client().get(srv.url("/"))
    finally:
        srv.stop()


async def test_async(tmp_path: Path) -> None:
    srv, _ = tls_server(tmp_path)
    try:
        with pytest.raises(TransportError):
            await AsyncClient().get(srv.url("/"))
    finally:
        srv.stop()
