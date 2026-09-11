"""The final check (FR-014): a call has returned only once it has run."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from hyperly import AsyncClient, CancelToken, Client, RequestCancelled, _client

from tests.support.server import Route, TestServer


@pytest.fixture
def pause() -> Iterator[list[object]]:
    """`pause[0]`, if set, is called just before each final check."""
    hooks: list[object] = [None]
    _client._before_final_check = lambda: hooks[0]() if hooks[0] else None  # type: ignore[operator]
    yield hooks
    _client._before_final_check = None


def test_a_cancel_inside_the_status_rule_is_seen_and_does_not_deadlock(server: TestServer) -> None:
    token = CancelToken()

    def rule(status: int) -> bool:
        token.cancel("from the rule")
        return True

    url = server.route("/ok", Route(body=b"fine"))
    with pytest.raises(RequestCancelled) as ei:
        Client(validate_status=rule).get(url, cancel_token=token)
    assert ei.value.reason == "from the rule"


async def test_a_cancel_inside_the_status_rule_is_seen_async(server: TestServer) -> None:
    token = CancelToken()

    def rule(status: int) -> bool:
        token.cancel("from the rule")
        return False  # a rejected status that is cancelled is cancelled, not a status error

    url = server.route("/bad", Route(status=500, body=b"error body"))
    with pytest.raises(RequestCancelled):
        await AsyncClient(validate_status=rule).get(url, cancel_token=token)


def test_cancel_before_the_last_look_wins_and_after_it_does_not(server: TestServer, pause: list[object]) -> None:
    url = server.route("/ok", Route(body=b"fine"))
    client = Client()
    for cancel_at, raises in ((3, True), (4, False)):  # three looks per call; a fourth never happens
        token = CancelToken()
        seen: list[int] = []

        def hook(token: CancelToken = token, seen: list[int] = seen, cancel_at: int = cancel_at) -> None:
            seen.append(1)
            if len(seen) == cancel_at:
                token.cancel()

        pause[0] = hook
        if raises:
            with pytest.raises(RequestCancelled):
                client.get(url, cancel_token=token)
        else:
            assert client.get(url, cancel_token=token).text == "fine"
        token.cancel()  # after return: changes nothing about the response already given


def test_a_rejected_response_with_its_error_body_is_cancelled_and_the_connection_is_pooled() -> None:
    server = TestServer(keep_alive=True).start()
    try:
        bad = server.route("/bad", Route(status=500, body=b"x" * 5000))
        ok = server.route("/ok", Route(body=b"fine"))
        client = Client()
        token = CancelToken()
        _client._before_final_check = token.cancel
        try:
            with pytest.raises(RequestCancelled):
                client.get(bad, cancel_token=token)
        finally:
            _client._before_final_check = None
        assert client.get(ok).text == "fine"
        assert server.connections == 1  # the body had arrived in full, so the connection went back to the pool
    finally:
        server.stop()
