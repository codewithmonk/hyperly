"""SC-008, run in a fresh process so the baseline is not an earlier test's allocator state:
ROUNDS rounds of 1,000 cancelled 8 MiB downloads in random phases must not make memory grow by more than
MAX_SLOPE per round (the mean change per round, leaving out the largest jump). Exit code 0 on success; prints the numbers."""

from __future__ import annotations

import asyncio
import gc
import itertools
import random
import subprocess
import sys

import psutil
from hyperly import AsyncClient, CancelToken

MIB = 1024 * 1024
WARMUP = 20  # the 50 open downloads fill the allocator over about 15 rounds, then it plateaus
ROUNDS = 25
MAX_SLOPE = 3 * MIB  # per round of 1,000 downloads; flags a leak of about 16 KiB per cancelled download, see SC-008


def trim() -> None:
    """Hands free memory back to the system (glibc keeps it otherwise), so RSS follows live memory."""
    if sys.platform == "linux":
        import ctypes

        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except AttributeError:
            pass  # musl has no malloc_trim and returns memory by itself
SERVER = """
import time
from tests.support.server import Route, TestServer
s = TestServer().start()
s.route("/big", Route(generated_size=8 * 1024 * 1024))
print(s.port, flush=True)
time.sleep(600)
"""


async def main(url: str) -> int:
    client = AsyncClient(max_requests=50)
    process = psutil.Process()

    async def round_of_1000() -> int:
        for _ in range(20):
            tokens = [CancelToken() for _ in range(50)]
            tasks = [asyncio.ensure_future(client.get(url, cancel_token=t, timeout=None)) for t in tokens]
            await asyncio.sleep(random.uniform(0.0, 0.03))
            for t in tokens:
                t.cancel("random")
            await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.sleep(0.2)
        gc.collect()
        trim()
        return process.memory_info().rss

    for _ in range(WARMUP):
        await round_of_1000()
    sizes = [await round_of_1000() for _ in range(ROUNDS)]
    await client.aclose()
    slope = growth_per_round(sizes)
    print(f"memory after each round (MiB): {[s // MIB for s in sizes]}; growth {slope / MIB:.1f} MiB per round")
    return 0 if slope <= MAX_SLOPE else 1


def growth_per_round(sizes: list[int]) -> float:
    """The mean change between consecutive rounds, leaving out the single largest jump. The allocator takes a
    block in a step now and then (up to 160 MiB seen on CI) and then plateaus; a leak adds to every round."""
    changes = [b - a for a, b in itertools.pairwise(sizes)]
    changes.remove(max(changes))
    return sum(changes) / len(changes)


if __name__ == "__main__":
    # the server runs in its own process, so only the client's memory is measured
    server = subprocess.Popen([sys.executable, "-c", SERVER], stdout=subprocess.PIPE, text=True)
    assert server.stdout is not None
    try:
        code = asyncio.run(main(f"http://127.0.0.1:{int(server.stdout.readline())}/big"))
    finally:
        server.kill()
    sys.exit(code)
