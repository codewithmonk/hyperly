from hyperly._client import _prepare
from hyperly._config import Settings


def test_defaults() -> None:
    # checked where they are applied: client settings (002) replaced the signature defaults
    call = _prepare(Settings(), "GET", "http://h.test/", {})
    assert call.send[6] == (30.0, None, None, None)
    assert call.send[7][:4] == (True, 5, False, False)
    assert (call.limit, call.kind, call.rule, call.error_body) == (67108864, "json", None, True)
