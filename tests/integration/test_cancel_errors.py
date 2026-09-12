"""Story 4: a cancel is never a timeout, and a timeout or failure is never a cancel (FR-011 to FR-014)."""

from __future__ import annotations

import asyncio
import sys
import threading
from typing import Any

import pytest
from hyperly import (
    AsyncClient,
    CancelToken,
    ConnectError,
    ConnectTimeout,
    DeadlineExceeded,
    HyperlyError,
    ReceiveTimeout,
    RequestCancelled,
    SendTimeout,
    TimeoutError,
    TransportError,
)

from tests.conftest import closed_port
from tests.support.server import Route, TestServer

LIMIT = 0.6  # a time limit that a cancel at CANCEL_AT always beats
CANCEL_AT = 0.2
BIG = bytes(32 * 1024 * 1024)


async def run(
    client: AsyncClient,
    url: str,
    token: CancelToken,
    cancel_at: float | None,
    **options: Any,
) -> BaseException:
    task = asyncio.ensure_future(
        client.request(options.pop("method", "GET"), url, cancel_token=token, **options)
    )
    if cancel_at is not None:
        await asyncio.sleep(cancel_at)
        token.cancel("why")
    try:
        await task
    except BaseException as e:  # noqa: BLE001 - the point is to see which one
        return e
    raise AssertionError("the call returned")


@pytest.fixture
def held(server: TestServer) -> Any:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    yield url
    release.set()


@pytest.fixture
def uploads() -> Any:
    server = TestServer(stall="upload").start()
    yield server
    server.stop()


async def test_each_time_limit_and_a_cancel_stay_distinct(
    held: str, uploads: TestServer
) -> None:
    send = {"method": "POST", "content": BIG, "timeout": None, "send_timeout": LIMIT}
    cases: list[tuple[type[TimeoutError], str, dict[str, Any]]] = [
        (ReceiveTimeout, held, {"timeout": None, "receive_timeout": LIMIT}),
        (DeadlineExceeded, held, {"timeout": LIMIT}),
        (SendTimeout, uploads.url("/"), send),
    ]
    for error, url, options in cases:
        client = AsyncClient()
        # no cancel: the 002 error, and never a cancel
        e = await run(client, url, CancelToken(), None, **dict(options))
        assert type(e) is error and not isinstance(e, RequestCancelled)
        # a cancel before the limit: a cancel, and never a timeout
        e = await run(client, url, CancelToken(), CANCEL_AT, **dict(options))
        assert isinstance(e, RequestCancelled)
        assert not isinstance(e, TimeoutError | TransportError)
        assert (
            isinstance(e, HyperlyError)
            and e.reason == "why"
            and e.category == "cancelled"
        )


async def test_a_connect_limit_that_waits_for_a_slot_and_a_cancel_stay_distinct(
    server: TestServer, held: str
) -> None:
    client = AsyncClient(max_requests=1)
    first = asyncio.ensure_future(client.get(held, timeout=None))
    await asyncio.sleep(0.1)
    e = await run(
        client, server.url("/x"), CancelToken(), None, timeout=None, connect_timeout=0.3
    )
    assert type(e) is ConnectTimeout
    e = await run(
        client,
        server.url("/x"),
        CancelToken(),
        CANCEL_AT,
        timeout=None,
        connect_timeout=LIMIT,
    )
    assert isinstance(e, RequestCancelled)
    first.cancel()


async def test_a_connection_failure_is_not_a_cancel_and_a_cancelled_token_wins_over_it() -> (
    None
):
    url = f"http://127.0.0.1:{closed_port()}/"
    e = await run(AsyncClient(), url, CancelToken(), None)
    assert isinstance(e, ConnectError) and not isinstance(e, RequestCancelled)
    token = CancelToken()
    token.cancel("early")
    e = await run(AsyncClient(), url, token, None)
    assert isinstance(e, RequestCancelled) and e.reason == "early"


async def test_the_error_carries_the_final_response_head_when_it_had_arrived(
    server: TestServer,
) -> None:
    url = server.route("/ok", Route(body=b"the body", headers=[("X-Mark", "1")]))
    token = CancelToken()

    def rule(_: int) -> bool:
        token.cancel("late")
        return True

    e = await run(
        AsyncClient(validate_status=rule),
        url,
        token,
        None,
    )
    assert isinstance(e, RequestCancelled)
    assert e.response is not None
    assert e.response.status_code == 200 and e.response.headers["x-mark"] == "1"
    assert e.response.content == b"" and e.response.history == ()


async def test_no_response_is_attached_before_the_headers_arrive(
    server: TestServer, held: str
) -> None:
    e = await run(AsyncClient(), held, CancelToken(), CANCEL_AT, timeout=None)
    assert (
        isinstance(e, RequestCancelled) and e.response is None and e.request is not None
    )


async def test_a_cancel_in_the_middle_of_a_redirect_attaches_nothing_of_the_3xx(
    server: TestServer, held: str
) -> None:
    server.route(
        "/start",
        Route(
            status=302,
            headers=[("Location", "/hold?secret=abc"), ("Set-Cookie", "sid=topsecret")],
        ),
    )
    e = await run(
        AsyncClient(), server.url("/start"), CancelToken(), CANCEL_AT, timeout=None
    )
    assert isinstance(e, RequestCancelled)
    assert e.response is None
    assert "topsecret" not in repr(e.__dict__) + str(e) and e.request is not None


async def test_the_message_and_repr_omit_the_reason_credentials_and_query_values(
    server: TestServer, held: str
) -> None:
    url = held.replace("http://", "http://user:hunter2@") + "?token=abc123"
    e = await run(AsyncClient(), url, CancelToken(), CANCEL_AT, timeout=None)
    assert isinstance(e, RequestCancelled) and e.reason == "why"
    text = str(e) + repr(e) + (e.message or "")
    assert not any(secret in text for secret in ("why", "hunter2", "abc123"))


@pytest.mark.skipif(sys.platform == "darwin", reason="needs timers accurate to 30 ms; the macOS runners are not")
async def test_a_cancel_just_before_the_send_limit_is_never_reported_as_a_send_timeout(
    uploads: TestServer,
) -> None:
    """The limit is looked at every 50 ms (research 11): a cancel inside that gap is a cancel."""
    for _ in range(3):
        e = await run(
            AsyncClient(),
            uploads.url("/"),
            CancelToken(),
            0.97,
            method="POST",
            content=BIG,
            timeout=None,
            send_timeout=1.0,
        )
        assert isinstance(e, RequestCancelled)
