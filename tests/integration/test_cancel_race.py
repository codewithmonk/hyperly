"""Story 7: cancel, completion and a time limit at the same instant give exactly one allowed outcome (SC-004)."""

from __future__ import annotations

import asyncio
import random
import threading
import time

import hyperly
from hyperly import (
    AsyncClient,
    CancelToken,
    Client,
    ReceiveTimeout,
    RequestCancelled,
    Response,
    _client,
)

from tests.support.server import Route, TestServer

BATCH = 100


async def test_cancel_and_the_servers_reply_released_together_always_give_one_allowed_outcome(
    server: TestServer,
) -> None:
    """10,000 calls: for each, the reply and the cancel are released from a barrier."""
    client = AsyncClient(max_requests=BATCH)
    tally = {"response": 0, "cancelled": 0}
    for _ in range(100):
        events = [threading.Event() for _ in range(BATCH)]
        tokens = [CancelToken() for _ in range(BATCH)]
        urls = [server.route(f"/r{id(e)}", Route(hold=e, body=b"ok")) for e in events]
        tasks = [
            asyncio.ensure_future(client.get(u, cancel_token=t, timeout=None)) for u, t in zip(urls, tokens, strict=True)
        ]
        await asyncio.sleep(0.25)  # all in flight at the server
        barrier = threading.Barrier(2)

        def release(events: list[threading.Event] = events, barrier: threading.Barrier = barrier) -> None:
            for e in events:
                barrier.wait(10)
                e.set()

        def cancel(tokens: list[CancelToken] = tokens, barrier: threading.Barrier = barrier) -> None:
            for t in tokens:
                barrier.wait(10)
                t.cancel("race")

        threads = [threading.Thread(target=release), threading.Thread(target=cancel)]
        for th in threads:
            th.start()
        results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 30)
        for th in threads:
            th.join()
        assert len(results) == BATCH
        for r in results:
            if isinstance(r, Response):
                assert r.status_code == 200 and r.text == "ok"
                tally["response"] += 1
            else:
                assert isinstance(r, RequestCancelled), r
                tally["cancelled"] += 1
    assert sum(tally.values()) == 10_000


async def test_cancel_and_a_receive_limit_at_the_same_moment_give_one_of_the_two(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    client = AsyncClient(max_requests=BATCH)
    loop = asyncio.get_running_loop()
    limit = 0.3
    outcomes = {"timeout": 0, "cancelled": 0}
    try:
        for _ in range(10):
            tokens = [CancelToken() for _ in range(BATCH)]
            tasks = [
                asyncio.ensure_future(client.get(url, cancel_token=t, timeout=None, receive_timeout=limit))
                for t in tokens
            ]
            for t in tokens:  # within a couple of milliseconds either side of the limit
                loop.call_later(limit + random.uniform(-0.003, 0.003), t.cancel, "race")
            for r in await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 30):
                assert isinstance(r, ReceiveTimeout | RequestCancelled), r
                outcomes["timeout" if isinstance(r, ReceiveTimeout) else "cancelled"] += 1
    finally:
        release.set()
    assert sum(outcomes.values()) == 1000


def test_a_call_that_has_not_returned_when_cancel_returns_raises_cancellation(server: TestServer) -> None:
    """FR-014: if `cancel()` returned before the call's last look, the call cannot succeed."""
    url = server.route("/ok", Route(body=b"ok"))
    client = Client()
    final_look = [0]

    def before_final_check() -> None:
        final_look[0] = time.monotonic_ns()  # the last of the calls to this hook is the one that counts

    _client._before_final_check = before_final_check
    cancelled = succeeded = 0
    try:
        for _ in range(1000):
            token = CancelToken()
            seen = len(server.requests)
            outcome: list[object] = []

            def call(token: CancelToken = token, outcome: list[object] = outcome) -> None:
                try:
                    outcome.append(client.get(url, cancel_token=token))
                except hyperly.HyperlyError as e:
                    outcome.append(e)

            worker = threading.Thread(target=call)
            worker.start()
            while len(server.requests) == seen:  # the server has the request
                pass
            time.sleep(random.uniform(0, 0.002))
            token.cancel()
            cancel_returned = time.monotonic_ns()
            worker.join(10)
            assert len(outcome) == 1 and not worker.is_alive()
            if isinstance(outcome[0], Response):
                succeeded += 1
                assert final_look[0] <= cancel_returned, "a call that had not returned when cancel() returned succeeded"
            else:
                assert isinstance(outcome[0], RequestCancelled)
                cancelled += 1
    finally:
        _client._before_final_check = None
    assert succeeded + cancelled == 1000
