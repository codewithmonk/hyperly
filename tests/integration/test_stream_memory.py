"""SC-005: streaming 1 GiB to a slow reader adds under 32 MiB, compressed or not."""

import asyncio
import time
import zlib

import psutil
import pytest
from hyperly import AsyncClient, Client

from tests.support.compressed import BROTLI_GIGABYTE, zstd_zeros
from tests.support.server import Route, TestServer

SIZE = 1024 * 1024 * 1024
BUDGET = 32 * 1024 * 1024


def gzipped_zeros(size: int) -> bytes:
    packer = zlib.compressobj(1, zlib.DEFLATED, 31)
    block = bytes(1024 * 1024)
    return b"".join(packer.compress(block) for _ in range(size // len(block))) + packer.flush()


def test_plain_gigabyte(server: TestServer) -> None:
    url = server.route("/big", Route(generated_size=SIZE))
    process = psutil.Process()
    with Client().stream("GET", url) as r:
        pieces = iter(r.iter_bytes())
        total = len(next(pieces))
        base = peak = process.memory_info().rss
        time.sleep(2)  # a paused reader: the server must be held back
        assert server.sent["/big"] - total < BUDGET
        for i, piece in enumerate(pieces):
            total += len(piece)
            if i % 256 == 0:
                peak = max(peak, process.memory_info().rss)
    assert total == SIZE
    assert peak - base < BUDGET, (peak - base) // 2**20


async def test_gzip_gigabyte(server: TestServer) -> None:
    body = gzipped_zeros(SIZE)
    url = server.route("/zip", Route(headers=[("Content-Encoding", "gzip")], body=body))
    process = psutil.Process()
    total = 0
    async with AsyncClient().stream("GET", url) as r:
        base = peak = process.memory_info().rss
        async for piece in r.aiter_bytes():
            if not total:
                await asyncio.sleep(1)
            total += len(piece)
            if total % (64 * 1024 * 1024) < len(piece):
                peak = max(peak, process.memory_info().rss)
    assert total == SIZE
    assert peak - base < BUDGET, (peak - base) // 2**20


def deflated_zeros() -> bytes:
    packer = zlib.compressobj(1)
    block = bytes(1024 * 1024)
    return b"".join(packer.compress(block) for _ in range(SIZE // len(block))) + packer.flush()


@pytest.mark.parametrize("encoding", ["deflate", "br", "zstd"])
def test_other_encodings_gigabyte(server: TestServer, encoding: str) -> None:
    if encoding == "deflate":
        body = deflated_zeros()
    else:
        body = BROTLI_GIGABYTE if encoding == "br" else zstd_zeros(8192)
    url = server.route("/z", Route(headers=[("Content-Encoding", encoding)], body=body))
    process = psutil.Process()
    total = 0
    base = peak = process.memory_info().rss
    with Client().stream("GET", url) as r:
        for piece in r.iter_bytes():
            total += len(piece)
            if total % (64 * 1024 * 1024) < len(piece):
                peak = max(peak, process.memory_info().rss)
    assert total == SIZE
    assert peak - base < BUDGET, (peak - base) // 2**20
