from __future__ import annotations

import socket
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import psutil
import pytest

from tests.support.server import TestServer


@pytest.fixture
def server() -> Iterator[TestServer]:
    s = TestServer().start()
    yield s
    s.stop()


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    s = TestServer().start()
    yield s.base_url
    s.stop()


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclass(frozen=True)
class Counts:
    connections: int
    threads: int


@pytest.fixture
def snapshot() -> Callable[[int], Counts]:
    """Client-side sockets to the server's port, plus live Python threads.

    Only connections whose *remote* port is the server's are counted, so the
    in-process server's own sockets never enter the baseline.
    """
    proc = psutil.Process()

    def take(server_port: int) -> Counts:
        conns = [
            c
            for c in proc.net_connections(kind="tcp")
            if c.raddr and c.raddr.port == server_port
        ]
        return Counts(len(conns), threading.active_count())

    return take
