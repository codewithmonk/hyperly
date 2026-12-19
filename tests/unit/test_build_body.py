import pytest
from hyperly._build import build_url, encode_body
from hyperly._config import UNSET, header_items


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        ((UNSET, UNSET, UNSET, UNSET), (None, None)),
        ((None, None, UNSET, None), (None, None)),
        ((b"x", UNSET, UNSET, UNSET), (b"x", "application/octet-stream")),
        ((UNSET, "é", UNSET, UNSET), (b"\xc3\xa9", "text/plain; charset=utf-8")),
        ((UNSET, UNSET, [1], UNSET), (b"[1]", "application/json")),
        ((UNSET, UNSET, UNSET, {"a": "1"}), (b"a=1", "application/x-www-form-urlencoded")),
    ],
)
def test_encode_body(kinds: tuple[object, ...], expected: tuple[bytes | None, str | None]) -> None:
    content, text, json, data = kinds
    assert encode_body(content, text, json, data) == expected


def test_double_slash_keeps_base_scheme() -> None:
    assert build_url("https://a.test/api", "//b.test/x") == "https://b.test/x"


def test_repeated_header_values() -> None:
    assert header_items({"X-A": ["1", "2"]}) == [("X-A", b"1"), ("X-A", b"2")]
