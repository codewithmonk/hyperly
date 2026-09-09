import pytest
from hyperly import AsyncClient, Client, DnsError


def test_sync() -> None:
    with pytest.raises(DnsError):
        Client().get("http://no-such-host.invalid/")


async def test_async() -> None:
    with pytest.raises(DnsError):
        await AsyncClient().get("http://no-such-host.invalid/")
