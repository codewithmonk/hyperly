"""Turns what the caller passed into what the engine sends: URL, headers, body."""

from __future__ import annotations

import json as _json
import re
from collections.abc import Mapping, Sequence
from urllib.parse import urlencode

from hyperly import _native
from hyperly._config import UNSET, invalid

_ABSOLUTE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def build_url(base: str | None, url: object) -> str:
    if not isinstance(url, str):
        raise invalid("url must be a str")
    if _ABSOLUTE.match(url):
        return url
    if url.startswith("//"):  # another host, never a path under the base
        if base is None:
            raise invalid("a URL starting with // needs a base_url for its scheme")
        return base.split(":", 1)[0] + ":" + url
    if base is None:
        if url.startswith(("/", "?")) or not url:
            raise invalid("relative URL needs a base_url")
        return url  # the engine rejects it as malformed or unsupported
    if not url:
        return base
    if url.startswith("?"):
        return base + url
    return base.rstrip("/") + "/" + url.lstrip("/")


def encoding_error(detail: str) -> _native.EncodingError:
    message = f"invalid_request error: {detail}"
    e = _native.EncodingError(message)
    e.category, e.host, e.message = "invalid_request", None, message
    return e


def encode_body(content: object, text: object, json: object, data: object) -> tuple[bytes | None, str | None]:
    """(body, default content type). At most one source; `json=None` is the JSON value null."""
    given = [content is not None and content is not UNSET, text is not None and text is not UNSET,
             json is not UNSET, data is not None and data is not UNSET]
    if sum(given) > 1:
        raise invalid("pass only one of content, text, json and data")
    try:
        if given[0]:
            if not isinstance(content, bytes | bytearray | memoryview):
                raise encoding_error("content must be bytes")
            return bytes(content), "application/octet-stream"
        if given[1]:
            if not isinstance(text, str):
                raise encoding_error("text must be a str")
            return text.encode(), "text/plain; charset=utf-8"
        if given[2]:
            encoded = _json.dumps(json, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
            return encoded.encode(), "application/json"
        if given[3]:
            if not isinstance(data, Mapping):
                raise encoding_error("data must be a mapping of form fields")
            pairs = []
            for key, value in data.items():
                if not isinstance(key, str) or not isinstance(value, str | int | float):
                    raise encoding_error("form keys must be str and values str or numbers")
                pairs.append((key, str(value)))
            return urlencode(pairs).encode(), "application/x-www-form-urlencoded"
    except (TypeError, ValueError, RecursionError):  # includes UnicodeEncodeError
        # `from None`: the original message can quote the caller's data
        raise encoding_error("the body could not be encoded") from None
    return None, None


type HeaderInput = Mapping[str, str | Sequence[str]]


def encode_headers(headers: object, content_type: str | None) -> list[tuple[str, bytes]]:
    pairs: list[tuple[str, bytes]] = []
    if headers is not None:
        if not isinstance(headers, Mapping):
            raise invalid("headers must be a mapping")
        for name, value in headers.items():
            for item in [value] if isinstance(value, str) else value:
                if not isinstance(name, str) or not isinstance(item, str):
                    raise invalid("header names and values must be str")
                try:
                    pairs.append((name, item.encode("latin-1")))
                except UnicodeEncodeError:
                    raise invalid("header value is not encodable as Latin-1") from None
    if content_type is not None and not any(n.lower() == "content-type" for n, _ in pairs):
        pairs.append(("content-type", content_type.encode()))
    return pairs
