from collections.abc import Iterable

import pytest
from hyperly import BodyTooLargeError
from hyperly._models import Lines, text_decoder


def decode(pieces: Iterable[bytes], encoding: str) -> str:
    decoder = text_decoder(encoding)
    return "".join(decoder.decode(p) for p in pieces) + decoder.decode(b"", True)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_characters_split_across_pieces(encoding: str) -> None:
    data = "aé€𝄞".encode(encoding)
    assert decode([data[i : i + 1] for i in range(len(data))], encoding) == "aé€𝄞"


@pytest.mark.parametrize("encoding", ["nonsense", "base64", "undefined", "idna"])
def test_unusable_charset_falls_back_to_utf8(encoding: str) -> None:
    assert decode(["é".encode()], encoding) == "é"


def lines(pieces: list[str], limit: int = 100) -> list[str]:
    splitter = Lines(limit)
    return [line for p in pieces for line in splitter.feed(p)] + splitter.finish()


def test_crlf_split_across_pieces() -> None:
    assert lines(["a\r", "\nb\n\n", "c"]) == ["a", "b", "", "c"]
    assert lines(["a\n"]) == ["a"]
    assert lines([]) == []
    assert lines(["a b\x0c"]) == ["a b\x0c"]  # only newlines end a line


def test_a_line_may_not_grow_without_bound() -> None:
    with pytest.raises(BodyTooLargeError):
        lines(["x" * 60, "x" * 60], limit=100)
