"""SC-008, run in a fresh process so the baseline is not an earlier test's allocator state:
1,000 cancelled 8 MiB downloads in random phases must leave memory within LIMIT of the baseline.
Exit code 0 on success; prints the numbers."""

from __future__ import annotations

import asyncio
import gc
import random
import subprocess
import sys
import time

import psutil
from hyperly import AsyncClient, CancelToken

MIB = 1024 * 1024
LIMIT = 64 * MIB  # calibrated, see SC-008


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

    async def round_of_1000() -> None:
        for _ in range(20):
            tokens = [CancelToken() for _ in range(50)]
            tasks = [asyncio.ensure_future(client.get(url, cancel_token=t, timeout=None)) for t in tokens]
            await asyncio.sleep(random.uniform(0.0, 0.03))
            for t in tokens:
                t.cancel("random")
            await asyncio.gather(*tasks, return_exceptions=True)

    await round_of_1000()  # warm-up: the allocator reaches its high-water mark, a leak keeps growing
    await asyncio.sleep(1)
    gc.collect()
    trim()
    base = process.memory_info().rss
    await round_of_1000()
    end = time.monotonic() + 5
    while True:
        gc.collect()
        trim()
        now = process.memory_info().rss
        if now <= base + LIMIT or time.monotonic() > end:
            break
        await asyncio.sleep(0.1)
    # Two more rounds, for the log only: memory the allocator keeps stops growing, a leak does not.
    later = []
    for _ in range(2):
        await round_of_1000()
        gc.collect()
        trim()
        later.append(process.memory_info().rss // MIB)
    await client.aclose()
    print(f"after two more rounds: {later} MiB")
    print(f"baseline {base // MIB} MiB, after {now // MIB} MiB")
    return 0 if now <= base + LIMIT else 1


if __name__ == "__main__":
    # the server runs in its own process, so only the client's memory is measured
    server = subprocess.Popen([sys.executable, "-c", SERVER], stdout=subprocess.PIPE, text=True)
    assert server.stdout is not None
    try:
        code = asyncio.run(main(f"http://127.0.0.1:{int(server.stdout.readline())}/big"))
    finally:
        server.kill()
    sys.exit(code)
