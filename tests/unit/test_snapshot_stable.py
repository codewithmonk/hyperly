from tests.support.server import TestServer


def test_counts_stable_at_idle(server: TestServer, snapshot) -> None:  # type: ignore[no-untyped-def]
    assert snapshot(server.port) == snapshot(server.port)
