"""Story 5: one token governs many requests; cancel is idempotent and harmless after completion (FR-004, FR-010)."""

from __future__ import annotations

import asyncio
import gc
import threading
import weakref

import pytest
from hyperly import AsyncClient, CancelToken, Client, RequestCancelled

from tests.support.server import Route, TestServer


def test_one_cancel_ends_100_requests_over_two_clients_two_threads_and_two_loops(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    ready = threading.Barrier(3)
    outcomes: list[object] = []
    lock = threading.Lock()

    def worker() -> None:
        async def main() -> None:
            client = AsyncClient()
            tasks = [asyncio.ensure_future(client.get(url, cancel_token=token, timeout=None)) for _ in range(50)]
            await asyncio.sleep(0.5)
            ready.wait(10)  # both loops have their 50 in flight
            results = await asyncio.gather(*tasks, return_exceptions=True)
            with lock:
                outcomes.extend(results)

        asyncio.run(main())

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    try:
        ready.wait(10)
        token.cancel("all")
        for t in threads:
            t.join(10)
        assert len(outcomes) == 100
        assert all(isinstance(o, RequestCancelled) and o.reason == "all" for o in outcomes)
    finally:
        release.set()


def test_one_cancel_ends_requests_of_two_sync_clients(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    results: list[object] = []

    def call(client: Client) -> None:
        try:
            client.get(url, cancel_token=token, timeout=None)
        except RequestCancelled as e:
            results.append(e)

    clients = [Client(), Client()]
    threads = [threading.Thread(target=call, args=(c,)) for c in clients for _ in range(5)]
    for t in threads:
        t.start()
    try:
        threading.Event().wait(0.4)
        token.cancel()
        for t in threads:
            t.join(10)
        assert len(results) == 10
    finally:
        release.set()


def test_cancel_after_completion_leaves_the_response_usable_and_is_harmless_twice(server: TestServer) -> None:
    url = server.route("/ok", Route(body=b'{"a": 1}'))
    token = CancelToken()
    response = Client().get(url, cancel_token=token)
    token.cancel("late")
    token.cancel("again")
    assert response.json() == {"a": 1} and response.content == b'{"a": 1}'
    assert token.reason == "late"


def test_a_finished_request_can_be_collected_while_the_token_lives(server: TestServer) -> None:
    """The token holds no reference to the requests it governed (data-model: no references to requests).
    The per-request status rule stands in for the request: it is kept by the call and the response."""
    url = server.route("/ok", Route(body=b"x"))
    token = CancelToken()

    def rule(status: int) -> bool:
        return True

    ref = weakref.ref(rule)
    response = Client().get(url, validate_status=rule, cancel_token=token)
    del rule, response
    gc.collect()
    assert ref() is None and not token.is_cancelled


def test_requests_on_another_token_are_not_affected(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release, body=b"done"))
    mine, theirs = CancelToken(), CancelToken()
    outcome: list[object] = []

    def call() -> None:
        outcome.append(Client().get(url, cancel_token=theirs, timeout=None))

    t = threading.Thread(target=call)
    t.start()
    try:
        threading.Event().wait(0.3)
        mine.cancel()
        threading.Event().wait(0.2)
        assert t.is_alive()  # still waiting; the other token's cancel did not touch it
    finally:
        release.set()
        t.join(10)
    assert outcome and outcome[0].text == "done"  # type: ignore[attr-defined]


def test_a_discarded_token_leaves_a_running_request_alone(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release, body=b"done"))
    outcome: list[object] = []

    def call() -> None:
        outcome.append(Client().get(url, cancel_token=CancelToken(), timeout=None))  # dropped at once

    t = threading.Thread(target=call)
    t.start()
    try:
        threading.Event().wait(0.3)
        gc.collect()
        assert t.is_alive()
    finally:
        release.set()
        t.join(10)
    assert outcome and outcome[0].text == "done"  # type: ignore[attr-defined]


async def test_closing_the_client_then_cancelling_still_ends_the_running_request(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    client = AsyncClient()
    task = asyncio.ensure_future(client.get(url, cancel_token=token, timeout=None))
    await asyncio.sleep(0.3)
    await client.aclose()  # 002 lets a running request finish
    assert not task.done()
    token.cancel("after close")
    try:
        with pytest.raises(RequestCancelled):
            await asyncio.wait_for(task, 2)
    finally:
        release.set()


async def test_cancel_from_inside_a_stream_loop_does_not_deadlock_and_after_the_last_piece_raises_nothing(
    server: TestServer,
) -> None:
    url = server.route("/big", Route(generated_size=2 * 1024 * 1024))
    client = AsyncClient()
    token = CancelToken()
    seen = 0
    with pytest.raises(RequestCancelled):
        async with client.stream("GET", url, cancel_token=token, timeout=10) as response:
            async for piece in response.aiter_bytes():
                seen += len(piece)
                token.cancel("from the loop")
    assert seen > 0  # the loop ran, and the cancel inside it did not hang
    late = CancelToken()
    async with client.stream("GET", url, cancel_token=late, timeout=10) as response:
        total = sum([len(piece) async for piece in response.aiter_bytes()])
        late.cancel("after the last piece")  # the stream had ended: nothing to cancel
    assert total == 2 * 1024 * 1024
