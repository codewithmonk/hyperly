import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hyperly import AsyncClient, Client

from tests.support.server import Recorded, Route, TestServer
from tests.support.tls import tls_server

SECRETS = {"Authorization": "Bearer t", "Cookie": "c=1", "Proxy-Authorization": "p", "X-Api-Key": "k"}
SENT = {**SECRETS, "X-Other": "o"}
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="a trusted test CA needs SSL_CERT_FILE (Linux)")


@pytest.fixture
def other() -> Iterator[TestServer]:
    s = TestServer().start()
    yield s
    s.stop()


def names(r: Recorded) -> set[str]:
    return {n.lower() for n, _ in r.headers} & {n.lower() for n in SENT}


def to(server: TestServer, path: str, target: str, status: int = 307) -> str:
    return server.route(path, Route(status=status, headers=[("Location", target)]))


ALL = {n.lower() for n in SENT}


@pytest.mark.parametrize("where", ["request", "client", "client-with-base"])
async def test_credentials_are_dropped_and_stay_dropped(server: TestServer, other: TestServer, where: str) -> None:
    # a -> other origin -> back to the first origin
    to(server, "/a", other.url("/b"))
    to(other, "/b", server.url("/c"))
    client_kw: dict[str, Any] = {"sensitive_headers": ["x-api-key"]}
    kw: dict[str, Any] = {}
    if where == "request":
        kw["headers"] = SENT
    else:
        client_kw["headers"] = SENT
    if where == "client-with-base":
        client_kw["base_url"] = server.base_url
    Client(**client_kw).get(server.url("/a"), **kw)
    await AsyncClient(**client_kw).get(server.url("/a"), **kw)
    first, last = server.recorded[0], server.recorded[1]
    assert names(first) == ALL
    assert names(other.recorded[0]) == names(last) == {"x-other"}
    assert [names(r) for r in other.recorded] == [{"x-other"}] * 2


def test_same_origin_hops_keep_everything(server: TestServer) -> None:
    to(server, "/a", "/b")
    Client().get(server.url("/a"), headers=SENT, sensitive_headers=["x-api-key"])
    assert names(server.recorded[-1]) == ALL


def test_allow_switch_forwards(server: TestServer, other: TestServer) -> None:
    to(server, "/a", other.url("/b"))
    Client(allow_cross_origin_auth=True).get(server.url("/a"), headers=SENT, sensitive_headers=["x-api-key"])
    assert names(other.recorded[0]) == ALL


def test_allow_switch_does_not_lift_base_url_scoping(server: TestServer, other: TestServer) -> None:
    Client(base_url=server.base_url, headers=SENT, allow_cross_origin_auth=True).get(other.url("/direct"))
    assert "authorization" not in names(other.recorded[0])


def test_url_credentials_do_not_follow(server: TestServer, other: TestServer) -> None:
    to(server, "/a", other.url("/b"))
    Client().get(f"http://u:p@127.0.0.1:{server.port}/a")
    assert server.recorded[0].get_all("authorization")
    assert other.recorded[0].get_all("authorization") == []


def test_user_info_in_location_is_ignored(server: TestServer, other: TestServer) -> None:
    to(server, "/a", f"http://evil:pw@127.0.0.1:{other.port}/b")
    r = Client().get(server.url("/a"))
    assert other.recorded[0].get_all("authorization") == []
    assert r.url == other.url("/b") and "pw" not in r.history[0].location


def test_a_custom_host_header_does_not_follow(server: TestServer, other: TestServer) -> None:
    to(server, "/a", other.url("/b"))
    Client().get(server.url("/a"), headers={"Host": "first.example"})
    assert other.recorded[0].get_all("host") == [f"127.0.0.1:{other.port}"]


def test_no_referer(server: TestServer, other: TestServer) -> None:
    to(server, "/a", other.url("/b"))
    Client().get(server.url("/a?token=secret"))
    assert other.recorded[0].get_all("referer") == []


@pytest.mark.parametrize("status", [307, 308])
def test_body_is_resent_to_another_origin(server: TestServer, other: TestServer, status: int) -> None:
    # the owner's decision: kept like browsers do; documented as a risk
    to(server, "/a", other.url("/b"), status)
    Client().post(server.url("/a"), data={"password": "x"})
    assert other.recorded[0].body == b"password=x"


def test_printed_history_has_no_query_or_user_info(server: TestServer) -> None:
    to(server, "/a", "/b?token=s3cret", 302)
    r = Client().get(server.url("/a") + "?key=s3cret")
    assert "s3cret" in r.history[0].url and "s3cret" in r.history[0].location  # readable on purpose
    assert "s3cret" not in repr(r.history) + repr(r) + str(r.history[0])


SCRIPT = """
import sys, hyperly
url, allow = sys.argv[1], sys.argv[2] == "1"
try:
    r = hyperly.Client(allow_https_downgrade=allow).get(url, headers={"Authorization": "Bearer t"})
    print("status", r.status_code, len(r.history))
except hyperly.RedirectError as e:
    print("refused", len(e.history), e)
"""


@linux_only
@pytest.mark.parametrize("allow", [False, True])
def test_https_to_http(tmp_path: Path, server: TestServer, allow: bool) -> None:
    secure, ca = tls_server(tmp_path)
    to(secure, "/a", server.url("/plain"), 302)
    try:
        out = subprocess.run(
            [sys.executable, "-c", SCRIPT, secure.url("/a"), "1" if allow else "0"],
            env={"SSL_CERT_FILE": str(ca), "PATH": ""}, capture_output=True, text=True, timeout=30,
        )
    finally:
        secure.stop()
    assert out.returncode == 0, out.stderr
    if allow:
        assert out.stdout.split() == ["status", "200", "1"]
        assert server.recorded[0].get_all("authorization") == []  # another origin all the same
    else:
        assert out.stdout.startswith("refused 1") and "https to http" in out.stdout
        assert server.requests == []


def test_client_credentials_stay_on_the_base_origin_even_when_allowed(
    server: TestServer, other: TestServer
) -> None:
    to(server, "/a", other.url("/b"))
    client = Client(
        base_url=server.base_url,
        headers={"Authorization": "client", "X-Api-Key": "client"},
        sensitive_headers=["x-api-key"],
        allow_cross_origin_auth=True,
    )
    client.get("/a", headers={"Cookie": "mine=1"})
    assert server.recorded[0].get_all("authorization") == ["client"]
    received = other.recorded[0]
    assert received.get_all("authorization") == [] and received.get_all("x-api-key") == []
    assert received.get_all("cookie") == ["mine=1"]  # the request's own header may be forwarded
