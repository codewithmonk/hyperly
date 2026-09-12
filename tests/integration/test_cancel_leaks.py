"""Story 8: nothing is left behind after cancels (SC-003, SC-005, SC-008, FR-015a)."""

from __future__ import annotations

import asyncio
import gc
import os
import random
import subprocess
import sys
import threading
import time
import tracemalloc
from pathlib import Path

import psutil
import pytest
from hyperly import AsyncClient, CancelToken, RequestCancelled

from tests.support.server import Route, TestServer

MIB = 1024 * 1024
PROC = psutil.Process()


def rss() -> int:
    return int(PROC.memory_info().rss)


def sockets_to(port: int) -> int:
    return sum(1 for c in PROC.net_connections(kind="tcp") if c.raddr and c.raddr.port == port)


def fds() -> int:
    return PROC.num_handles() if sys.platform == "win32" else PROC.num_fds()  # type: ignore[attr-defined]


async def settle(measure, baseline: int, what: str, seconds: float = 5.0) -> None:  # type: ignore[no-untyped-def]
    """Polls until `measure()` is back to `baseline`; fails, naming `what`, if it never is."""
    end = time.monotonic() + seconds
    while True:
        gc.collect()
        now = measure()
        if now <= baseline:
            return
        if time.monotonic() > end:
            raise AssertionError(f"{what} grew: {baseline} -> {now}")
        await asyncio.sleep(0.1)


async def test_the_stalled_upload_frees_the_call_the_slot_and_the_memory_at_once(server: TestServer) -> None:
    """FR-015a: the connection of a stalled upload stays, the data does not (T036, T037)."""
    stalled = TestServer(stall="never-reads").start()
    try:
        ok = server.route("/ok", Route(body=b"fine"))
        client = AsyncClient(max_requests=1)
        await client.get(ok)  # warm up the runtime and the pool
        gc.collect()
        tracemalloc.start()  # Python's own view: the allocator may keep freed pages, this does not
        base = tracemalloc.get_traced_memory()[0]
        data = os.urandom(32 * MIB)
        token = CancelToken()
        task = asyncio.ensure_future(client.post(stalled.url("/"), content=data, cancel_token=token, timeout=None))
        await asyncio.sleep(1)  # the socket buffers are full; the upload has stalled
        assert not task.done()
        started = time.monotonic()
        token.cancel("stop")
        with pytest.raises(RequestCancelled):
            await task
        assert time.monotonic() - started < 0.1  # the call returned at once
        assert (await asyncio.wait_for(client.get(ok), 2)).text == "fine"  # and the only slot is free
        del data, task
        await settle(lambda: tracemalloc.get_traced_memory()[0], base + 8 * MIB, "memory", seconds=1.0)
    finally:
        tracemalloc.stop()
        stalled.stop()


@pytest.mark.skipif(sys.platform != "linux", reason="the release time is measured on Linux only (research 2)")
async def test_the_stalled_uploads_socket_is_gone_by_45_seconds() -> None:
    stalled = TestServer(stall="never-reads").start()
    try:
        client = AsyncClient()
        token = CancelToken()
        task = asyncio.ensure_future(
            client.post(stalled.url("/"), content=bytes(32 * MIB), cancel_token=token, timeout=None)
        )
        await asyncio.sleep(1)
        token.cancel("stop")
        with pytest.raises(RequestCancelled):
            await task
        end = time.monotonic() + 45
        while sockets_to(stalled.port) and time.monotonic() < end:
            await asyncio.sleep(0.5)
        assert sockets_to(stalled.port) == 0, "the stalled upload's socket was still open after 45 s"
    finally:
        stalled.stop()


def routes(server: TestServer) -> dict[str, str]:
    held = threading.Event()
    return {
        "hold": server.route("/hold", Route(hold=held)),
        "hop": server.route("/hop", Route(status=302, headers=[("Location", "/hold")])),
        "stuck": server.route("/stuck", Route(body=b"ab", declared_length=10, hang=True)),
        "big": server.route("/big", Route(generated_size=8 * MIB)),
        "ok": server.route("/ok", Route(body=b"fine")),
    }


async def one_call(client: AsyncClient, urls: dict[str, str], phase: str, token: CancelToken) -> object:
    """One call that ends by a cancel in `phase`, or by completing first."""
    if phase == "stream-idle":
        async with client.stream("GET", urls["stuck"], cancel_token=token, timeout=None):
            await asyncio.sleep(1)  # the cancel comes while nobody reads
        return None
    if phase == "stream-reading":
        async with client.stream("GET", urls["big"], cancel_token=token, timeout=None) as response:
            async for _ in response.aiter_bytes():
                await asyncio.sleep(0.001)
        return None
    url = {"headers": urls["hold"], "redirect": urls["hop"], "body": urls["stuck"], "download": urls["big"]}.get(
        phase, urls["hold"]
    )
    return await client.get(url, cancel_token=token, timeout=None)


PHASES = ["headers", "redirect", "body", "download", "stream-idle", "stream-reading", "queued"]


async def cancel_in_random_phases(client: AsyncClient, urls: dict[str, str], count: int, batch: int = 100) -> int:
    """Returns how many calls ended in `RequestCancelled`; every other outcome must be a plain success."""
    cancelled = 0
    for _ in range(count // batch):
        tokens = [CancelToken() for _ in range(batch)]
        tasks = [
            asyncio.ensure_future(one_call(client, urls, random.choice(PHASES), t))
            for t in tokens
        ]
        for t in tokens:
            if random.random() < 0.05:
                t.cancel("before")  # some are cancelled before they are sent
        await asyncio.sleep(random.uniform(0, 0.05))
        for t in tokens:
            t.cancel("random")
        for r in await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 30):
            if isinstance(r, RequestCancelled):
                cancelled += 1
            else:
                assert r is None or not isinstance(r, BaseException), r
    return cancelled


async def test_5000_cancels_in_random_phases_leave_every_count_at_its_baseline(server: TestServer) -> None:
    urls = routes(server)
    client = AsyncClient(max_requests=50)  # so some calls are queued for a slot
    await cancel_in_random_phases(client, urls, 200)  # warm up: runtime threads, pool, buffers
    await asyncio.sleep(1)
    gc.collect()
    base = {
        "file descriptors": fds(),
        "sockets": sockets_to(server.port),
        "threads": PROC.num_threads(),
        "python threads": threading.active_count(),
        "asyncio tasks": len(asyncio.all_tasks()),
    }
    cancelled = await cancel_in_random_phases(client, urls, 5000)
    assert cancelled > 2500  # most calls were stopped by the cancel, not by finishing first
    measures = {
        "file descriptors": fds,
        "sockets": lambda: sockets_to(server.port),
        "threads": PROC.num_threads,
        "python threads": threading.active_count,
        "asyncio tasks": lambda: len(asyncio.all_tasks()),
    }
    for what, measure in measures.items():
        # the runtime's idle helper threads retire after tokio's 10 s keep-alive
        await settle(measure, base[what], what, seconds=15 if what == "threads" else 30 if sys.platform == "win32" else 5)
    # every slot is free again: as many calls as there are slots all finish
    results = await asyncio.wait_for(asyncio.gather(*[client.get(urls["ok"]) for _ in range(50)]), 10)
    assert all(r.text == "fine" for r in results)
    await client.aclose()


def test_1000_cancelled_8_mib_downloads_return_the_memory() -> None:
    """In a fresh process: see `tests/support/download_memory.py` (SC-008)."""
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run(
        [sys.executable, "-m", "tests.support.download_memory"], cwd=root, capture_output=True, text=True, timeout=120
    )
    assert out.returncode == 0, out.stdout + out.stderr


async def test_a_token_that_is_never_cancelled_costs_under_1_mib_over_10000_requests(server: TestServer) -> None:
    """Python's allocations are counted exactly (tracemalloc, one run each). The native side is the same code on
    every build, so its process memory is compared too, but only where RSS is steady enough to see 1 MiB: Linux
    with the GIL."""
    url = server.route("/ok", Route(body=b"fine"))
    client = AsyncClient(max_requests=100)

    async def calls(token: CancelToken | None, rounds: int = 100) -> None:
        for _ in range(rounds):
            await asyncio.gather(*[client.get(url, cancel_token=token) for _ in range(100)])

    async def python_growth(token: CancelToken | None) -> int:
        gc.collect()
        before = tracemalloc.get_traced_memory()[0]
        await calls(token, 5)  # 500 calls: tracemalloc is slow, so the 1 MiB per 10,000 is scaled
        gc.collect()
        return tracemalloc.get_traced_memory()[0] - before

    tracemalloc.start()
    try:
        await calls(CancelToken(), 3)
        plain, with_token = await python_growth(None), await python_growth(CancelToken())
    finally:
        tracemalloc.stop()
    allowed = MIB * 500 // 10000
    assert with_token - plain < allowed, f"{with_token - plain} Python bytes more with a token ({with_token} / {plain})"

    if sys.platform == "linux" and sys._is_gil_enabled():
        async def process_growth(token: CancelToken | None) -> int:
            gc.collect()
            before = rss()
            await calls(token)
            gc.collect()
            return rss() - before

        await process_growth(CancelToken())  # one warm-up, shared by both runs
        # alternate the two so a drift in the allocator hits both; compare the middle ones
        plain_runs, token_runs = [], []
        for _ in range(3):
            plain_runs.append(await process_growth(None))
            token_runs.append(await process_growth(CancelToken()))
        extra = sorted(token_runs)[1] - sorted(plain_runs)[1]
        assert extra < MIB, f"{extra} bytes more with a token (with {sorted(token_runs)}, without {sorted(plain_runs)})"
    await client.aclose()
