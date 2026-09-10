from hyperly._client import _prepare
from hyperly._config import Settings


def test_defaults() -> None:
    # checked where they are applied: client settings (002) replaced the signature defaults
    args, limit, kind = _prepare(Settings(), "GET", "http://h.test/", {})
    assert args[-1] == 30.0
    assert (limit, kind) == (67108864, "json")
