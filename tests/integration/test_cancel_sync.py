"""Story 3: a blocked sync call ends when another thread cancels, and on Ctrl-C (FR-016, FR-021)."""

from __future__ import annotations

import signal
import sys
import threading
import time

import pytest
from hyperly import CancelToken, Client, RequestCancelled

from tests.support.server import Route, TestServer

LIMIT = {"win32": 0.25, "darwin": 0.3}.get(sys.platform, 0.1)  # FR-021: Ctrl-C latency


def after(delay: float, action) -> threading.Thread:  # type: ignore[no-untyped-def]
    t = threading.Timer(delay, action)
    t.start()
    return t


def test_a_blocked_call_ends_within_100_ms_of_a_cancel_from_another_thread(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    cancelled_at: list[float] = []

    def cancel() -> None:
        cancelled_at.append(time.monotonic())
        token.cancel("other thread")

    timer = after(0.3, cancel)
    try:
        with pytest.raises(RequestCancelled) as ei:
            Client().get(url, cancel_token=token, timeout=None)
        assert time.monotonic() - cancelled_at[0] < 0.1
        assert ei.value.reason == "other thread"
    finally:
        release.set()
        timer.join()


def test_the_gil_is_free_while_a_call_is_blocked(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    token = CancelToken()
    ticks = 0
    stop = threading.Event()

    def count() -> None:
        nonlocal ticks
        while not stop.is_set():
            ticks += 1
            time.sleep(0.005)

    counter = threading.Thread(target=count)
    counter.start()
    timer = after(0.5, token.cancel)
    try:
        with pytest.raises(RequestCancelled):
            Client().get(url, cancel_token=token, timeout=None)
    finally:
        stop.set()
        release.set()
        counter.join()
        timer.join()
    assert ticks > 8  # a held GIL would leave it near zero (macOS sleeps in steps of 25 ms, so about 20 ticks)


def test_sigint_in_a_blocked_call_raises_keyboard_interrupt_and_abandons_the_request(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))
    sent_at: list[float] = []

    def interrupt() -> None:
        sent_at.append(time.monotonic())
        signal.raise_signal(signal.SIGINT)

    timer = after(0.3, interrupt)
    try:
        with pytest.raises(KeyboardInterrupt):
            Client().get(url, timeout=None)
        assert time.monotonic() - sent_at[0] < LIMIT
        deadline = time.monotonic() + 1
        while not server.closed and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.closed  # the request was abandoned
    finally:
        release.set()
        timer.join()


def test_a_program_handler_that_does_not_raise_leaves_the_call_running(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release, body=b"done"))
    seen: list[int] = []
    previous = signal.signal(signal.SIGINT, lambda *_: seen.append(1))
    timer = after(0.3, lambda: signal.raise_signal(signal.SIGINT))
    releaser = after(0.8, release.set)
    try:
        assert Client().get(url, timeout=None).text == "done"
        assert seen == [1]
    finally:
        signal.signal(signal.SIGINT, previous)
        release.set()
        timer.join()
        releaser.join()


def test_a_handler_that_raises_abandons_the_request(server: TestServer) -> None:
    release = threading.Event()
    url = server.route("/hold", Route(hold=release))

    def handler(*_: object) -> None:
        raise RuntimeError("stop")

    previous = signal.signal(signal.SIGINT, handler)
    timer = after(0.3, lambda: signal.raise_signal(signal.SIGINT))
    try:
        with pytest.raises(RuntimeError, match="stop"):
            Client().get(url, timeout=None)
    finally:
        signal.signal(signal.SIGINT, previous)
        release.set()
        timer.join()
