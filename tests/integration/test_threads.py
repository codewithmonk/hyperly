import json
from concurrent.futures import ThreadPoolExecutor

from hyperly import Client, StatusError

from tests.support.server import Route, TestServer


def test_16_threads_share_one_client(server: TestServer) -> None:
    c = Client()
    paths = [f"/t{i}" for i in range(16)]
    with ThreadPoolExecutor(16) as ex:
        out = list(ex.map(lambda p: c.get(server.url(p)).content, paths))
    assert out == [p.encode() for p in paths]


def test_mixed_work_on_one_client(server: TestServer) -> None:
    server.route("/no", Route(status=500, body=b"no"))
    server.route("/hop", Route(status=302, headers=[("Location", "/there")]))
    client = Client(base_url=server.base_url, headers={"X-Base": "b"}, max_requests=4)

    def work(i: int) -> str:
        match i % 5:
            case 0:
                return client.get(f"g{i}", params={"i": i}).text
            case 1:
                client.post(f"p{i}", json={"i": i})
                sent = [r for r in server.recorded if r.path == f"/p{i}"]
                assert json.loads(sent[0].body) == {"i": i} and sent[0].get_all("x-base") == ["b"]
                return "posted"
            case 2:
                with client.stream("GET", f"s{i}") as r:
                    return b"".join(r.iter_bytes()).decode()
            case 3:
                try:
                    client.get("no", validate_status=lambda s: s < 400)
                except StatusError as e:
                    assert e.response is not None
                    return e.response.text
                raise AssertionError("not raised")
            case _:
                return client.get("hop").text

    with ThreadPoolExecutor(16) as ex:
        out = list(ex.map(work, range(200)))
    for i, got in enumerate(out):
        assert got == [f"/g{i}?i={i}", "posted", f"/s{i}", "no", "/there"][i % 5]
