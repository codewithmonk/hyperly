"""SC-007: a burst of cancels does not block the event loop (FR-018).

The bound for 1,000 cancels is relative to feature 002's own cost of 1,000 failed calls, because the 002 bridge
takes the GIL once per completed future (specs/003-cancellation/spec.md, SC-007).
"""

from __future__ import annotations

import asyncio
import statistics
import threading
import time

from hyperly import AsyncClient, CancelToken, RequestCancelled

from tests.integration.test_cancel_leaks import cancel_in_random_phases, routes
from tests.integration.test_event_loop import MAX_GAP
from tests.support.server import Route, TestServer

SLACK = 0.010  # seconds added to the relative bound
FACTOR = 1.25


async def gap_of(work) -> float:  # type: ignore[no-untyped-def]
    """The longest time the event loop was late while `work()` ran."""
    gaps: list[float] = []
    stop = False

    async def beat() -> None:
        last = time.monotonic()
        while not stop:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            gaps.append(now - last - 0.005)
            last = now

    heart = asyncio.create_task(beat())
    await asyncio.sleep(0.05)
    try:
        await work()
    finally:
        stop = True
        await heart
    return max(gaps)


def cancel_burst(url: str, count: int):  # type: ignore[no-untyped-def]
    """Starts `count` requests on one token with a single slot (the rest queue; the test server cannot hold 1,000 sockets), then cancels it."""

    async def work() -> None:
        client = AsyncClient(max_requests=1)
        token = CancelToken()
        tasks = [asyncio.ensure_future(client.get(url, cancel_token=token, timeout=None)) for _ in range(count)]
        await asyncio.sleep(0.5)
        token.cancel("burst")
        results = await asyncio.gather(*tasks, return_exceptions=True)
        assert all(isinstance(r, RequestCancelled) for r in results)
        await client.aclose()

    return work


def failure_burst(count: int):  # type: ignore[no-untyped-def]
    """Feature 002's own burst: `count` calls that all fail at once."""

    async def work() -> None:
        client = AsyncClient(max_requests=count)
        await asyncio.gather(*[client.get("http://127.0.0.1:1/") for _ in range(count)], return_exceptions=True)
        await client.aclose()

    return work


async def test_100_cancels_at_once_stay_under_the_loop_gap_limit(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    try:
        best = min([await gap_of(cancel_burst(url, 100)) for _ in range(3)])
        assert best < MAX_GAP, f"{best * 1000:.1f} ms"
    finally:
        release.set()


async def test_1000_cancels_stay_under_the_loop_limit_or_cost_no_more_than_1000_failures_do(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    try:
        cancels, failures = [], []
        for _ in range(5):  # alternate, so a slow machine slows both the same
            failures.append(await gap_of(failure_burst(1000)))
            cancels.append(await gap_of(cancel_burst(url, 1000)))
        # best cancel run: library blocking repeats in every run, a stalled machine does not (as in 002's helper)
        cancel, failure = min(cancels), statistics.median(failures)
        # the loop limit where the machine can meet it (CI on Linux: 34 ms), else relative to 002's own burst
        assert cancel <= max(MAX_GAP, FACTOR * failure + SLACK), f"cancels {cancels}, failures {failures}"
    finally:
        release.set()


async def test_random_phase_cancels_in_batches_of_100_stay_under_the_loop_gap_limit(server: TestServer) -> None:
    urls = routes(server)
    client = AsyncClient(max_requests=50)
    await cancel_in_random_phases(client, urls, 200)  # warm up
    best = min([await gap_of(lambda: cancel_in_random_phases(client, urls, 1000)) for _ in range(3)])
    assert best < MAX_GAP, f"{best * 1000:.1f} ms"
    await client.aclose()
