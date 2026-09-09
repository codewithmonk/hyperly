import pytest
from hyperly import AsyncClient, Client, ConnectError

from tests.conftest import closed_port


def test_sync() -> None:
    with pytest.raises(ConnectError):
        Client().get(f"http://127.0.0.1:{closed_port()}/")


async def test_async() -> None:
    with pytest.raises(ConnectError):
        await AsyncClient().get(f"http://127.0.0.1:{closed_port()}/")
