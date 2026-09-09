import pytest
from hyperly import Client, HyperlyError

from tests.conftest import closed_port


def test_message_has_category_and_host_only() -> None:
    port = closed_port()
    with pytest.raises(HyperlyError) as ei:
        Client().get(f"http://user:pw@127.0.0.1:{port}/secret/path?token=abc")
    e = ei.value
    assert e.category == "connect" and e.host == "127.0.0.1"
    for leaked in ("user", "pw", "secret", "path", "token", "abc"):
        assert leaked not in e.message and leaked not in str(e)
    assert "127.0.0.1" in e.message and "connect" in e.message
