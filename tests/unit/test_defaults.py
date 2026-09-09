import inspect

from hyperly import AsyncClient, Client


def test_defaults() -> None:
    for fn in (Client.get, AsyncClient.get):
        p = inspect.signature(fn).parameters
        assert p["timeout"].default == 30.0
        assert p["max_body_size"].default == 67108864
