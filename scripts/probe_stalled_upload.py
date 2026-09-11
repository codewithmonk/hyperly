"""Measure how long a client socket stays open after a large upload to a server that stopped reading
is ended by task cancel, send timeout, total timeout, or (when present) a cancel token.

Prints one line per run: "<os> <case> run <n>: closed after <s> s" or "... still open after <cap> s".
Run in CI on every OS (specs/003-cancellation/research.md section 2). Needs a built hyperly and psutil."""

from __future__ import annotations

import argparse
import asyncio
import os
import platform
import socket
import threading
import time
from collections.abc import Awaitable, Callable

import hyperly
import psutil

SIZE = 32 << 20


def never_reads() -> tuple[int, socket.socket]:
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    s.bind(("127.0.0.1", 0))
    s.listen()
    kept: list[socket.socket] = []  # holds accepted sockets open so the server never closes them

    def accept() -> None:
        for _ in range(1000):
            kept.append(s.accept()[0])

    threading.Thread(target=accept, daemon=True).start()
    return int(s.getsockname()[1]), s


def open_to(port: int) -> int:
    return sum(1 for c in psutil.Process().net_connections("tcp") if c.raddr and c.raddr.port == port)


async def end_by_cancel(client: hyperly.AsyncClient, url: str) -> None:
    task = asyncio.create_task(client.post(url, content=b"x" * SIZE))
    await asyncio.sleep(1)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def end_by_error(client: hyperly.AsyncClient, url: str, **limit: float) -> None:
    try:
        await client.post(url, content=b"x" * SIZE, **limit)  # type: ignore[arg-type]
    except hyperly.HyperlyError:
        pass


async def end_by_token(client: hyperly.AsyncClient, url: str) -> None:
    token = hyperly.CancelToken()  # type: ignore[attr-defined]
    task = asyncio.create_task(client.post(url, content=b"x" * SIZE, cancel_token=token))  # type: ignore[call-arg]
    await asyncio.sleep(1)
    token.cancel("probe")
    try:
        await task
    except hyperly.HyperlyError:
        pass


async def measure(case: str, end: Callable[[hyperly.AsyncClient, str], Awaitable[None]], run: int, cap: float) -> str:
    port, server = never_reads()
    client = hyperly.AsyncClient()
    url = f"http://127.0.0.1:{port}/"
    await end(client, url)
    start = time.monotonic()
    while open_to(port) and time.monotonic() - start < cap:
        await asyncio.sleep(1)
    left = open_to(port)
    took = time.monotonic() - start
    server.close()
    result = f"still open after {cap:.0f} s" if left else f"closed after {took:.0f} s"
    return f"{platform.system()} {case} run {run}: {result}"


async def main(runs: int, cap: float) -> list[str]:
    cases: dict[str, Callable[[hyperly.AsyncClient, str], Awaitable[None]]] = {
        "task cancel": end_by_cancel,
        "send_timeout=0.5": lambda c, u: end_by_error(c, u, send_timeout=0.5),
        "timeout=0.5": lambda c, u: end_by_error(c, u, timeout=0.5),
    }
    if hasattr(hyperly, "CancelToken"):
        cases["token cancel"] = end_by_token
    lines: list[str] = []
    for run in range(1, runs + 1):
        # the cases of one run overlap, so the wait is that of the slowest
        for line in await asyncio.gather(*(measure(n, e, run, cap) for n, e in cases.items())):
            print(line, flush=True)
            lines.append(line)
    return lines


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--cap", type=float, default=600, help="seconds to wait for the socket to close")
    args = ap.parse_args()
    out = asyncio.run(main(args.runs, args.cap))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Stalled upload: time until the client socket closes\n\n" + "\n".join(f"- {x}" for x in out) + "\n")
