import threading

from hyperly import Client

from tests.support.server import Route, TestServer


def test_other_threads_run_during_sync_get(server: TestServer) -> None:
    url = server.route("/slow", Route(delay=1.0, body=b"ok"))
    count = 0
    stop = threading.Event()

    def spin() -> None:
        nonlocal count
        while not stop.is_set():
            count += 1
            stop.wait(0.001)

    t = threading.Thread(target=spin)
    t.start()
    try:
        Client().get(url)
    finally:
        stop.set()
        t.join()
    assert count >= 20  # a held GIL gives a handful; slow macOS timers give about 50
