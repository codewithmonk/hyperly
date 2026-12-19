"""Turns what the caller passed into what the engine sends: URL, headers, body."""

from __future__ import annotations

import json as _json
import re
from collections.abc import Mapping, Sequence
from urllib.parse import quote_plus, unquote_plus, urlencode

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


def encode_body(
    content: object, text: object, json: object, data: object, list_style: str = "repeat"
) -> tuple[bytes | None, str | None]:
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
            pairs = [pair for key, value in data.items() for pair in _flatten(_key(key), value, list_style)]
            return urlencode(pairs).encode(), "application/x-www-form-urlencoded"
    except (TypeError, ValueError, RecursionError, _native.InvalidRequestError) as e:  # includes UnicodeEncodeError
        if isinstance(e, _native.EncodingError):
            raise
        # `from None`: the original message can quote the caller's data
        raise encoding_error("the body could not be encoded") from None
    return None, None


def _key(key: object) -> str:
    if not isinstance(key, str):
        raise invalid("parameter names must be str")
    return key


def _flatten(key: str, value: object, style: str) -> list[tuple[str, str]]:
    """One parameter as (name, value) pairs. `None` and empty containers give nothing."""
    if value is None:
        return []
    if isinstance(value, bool):  # before int: bool is a subclass
        return [(key, "true" if value else "false")]
    if isinstance(value, str | int | float):
        return [(key, str(value))]
    if isinstance(value, Mapping):
        return [p for k, v in value.items() for p in _flatten(f"{key}[{_key(k)}]", v, style)]
    if isinstance(value, list | tuple):
        items = [v for v in value if v is not None]
        pairs = []
        for i, item in enumerate(items):
            name = key if style == "repeat" else f"{key}[]" if style == "brackets" else f"{key}[{i}]"
            pairs += _flatten(name, item, style)
        return pairs
    raise invalid(f"unsupported parameter value type: {type(value).__name__}")


def _top(name: str) -> str:
    """The parameter a query name belongs to: `f[x][]` is part of `f`."""
    return name.split("[", 1)[0]


def add_query(url: str, client: Mapping[str, object], request: object, style: str) -> str:
    """Merge by parameter: client < query already in the URL < request. `None` in the request removes."""
    if request is not None and not isinstance(request, Mapping):
        raise invalid("params must be a mapping")
    request = dict(request or {})
    if not client and not request:
        return url  # leave the caller's query exactly as written
    url, hash_, fragment = url.partition("#")
    url, _, query = url.partition("?")
    replaced = {_top(_key(k)) for k in request}
    existing = [part for part in query.split("&") if part]
    kept = [part for part in existing if _top(unquote_plus(part.partition("=")[0])) not in replaced]
    in_url = {_top(unquote_plus(part.partition("=")[0])) for part in existing}

    def encode(params: Mapping[str, object], skip: set[str]) -> list[str]:
        try:
            return [
                f"{quote_plus(name)}={quote_plus(value)}"
                for key, raw in params.items()
                if _top(_key(key)) not in skip
                for name, value in _flatten(key, raw, style)
            ]
        except (ValueError, RecursionError):
            raise invalid("a parameter could not be encoded") from None

    parts = encode(client, in_url | replaced) + kept + encode(request, set())
    return url + ("?" + "&".join(parts) if parts else "") + hash_ + fragment


type HeaderInput = Mapping[str, str | Sequence[str] | None]
