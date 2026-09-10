"""Settings, the "not given" marker and their validation."""

from __future__ import annotations

import enum
from typing import Final
from urllib.parse import urlsplit

from hyperly import _native


class Unset(enum.Enum):
    """"Not given" (inherit), as opposed to `None` (turn off)."""

    UNSET = enum.auto()


UNSET: Final = Unset.UNSET


def invalid(detail: str) -> _native.InvalidRequestError:
    """Same shape as the Rust-raised errors: category, host, message."""
    message = f"invalid_request error: {detail}"
    e = _native.InvalidRequestError(message)
    e.category, e.host, e.message = "invalid_request", None, message
    return e


def base_url(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise invalid("base_url must be a str")
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        raise invalid("base_url is malformed") from None
    if parts.scheme not in ("http", "https") or not host:
        raise invalid("base_url must be an absolute http or https URL")
    if "?" in value or "#" in value:
        raise invalid("base_url must not have a query or fragment")
    return value
