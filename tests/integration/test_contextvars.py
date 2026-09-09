import contextvars

from hyperly import AsyncClient

from tests.support.server import TestServer

var: contextvars.ContextVar[str] = contextvars.ContextVar("var", default="unset")


async def test_contextvar_survives_await(server: TestServer) -> None:
    var.set("mine")
    await AsyncClient().get(server.url("/"))
    assert var.get() == "mine"
