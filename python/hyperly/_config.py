"""Settings, the "not given" marker and their validation."""

from __future__ import annotations

import copy
import enum
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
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


CREDENTIAL_HEADERS: Final = frozenset({"authorization", "cookie", "proxy-authorization"})
LIST_STYLES: Final = ("repeat", "brackets", "indices")
RESPONSE_TYPES: Final = ("json", "text", "bytes", "stream")
DEFAULT_MAX_BODY_SIZE: Final = 64 * 1024 * 1024
_U64_MAX: Final = 2**64 - 1
MAX_TIMEOUT: Final = 365 * 24 * 3600.0  # one year; larger values are almost certainly mistakes
DEFAULT_TIMEOUT: Final = 30.0
# (total, connect, send, receive) when neither the request nor the client says otherwise
BUFFERED_LIMITS: Final = (DEFAULT_TIMEOUT, None, None, None)
STREAM_LIMITS: Final = (None, DEFAULT_TIMEOUT, None, DEFAULT_TIMEOUT)

type Timeout = float | None | Unset  # not given, off, or seconds

type HeaderItems = list[tuple[str, bytes | None]]  # None: remove the client's header


def header_items(headers: object) -> HeaderItems:
    if headers is None:
        return []
    if not isinstance(headers, Mapping):
        raise invalid("headers must be a mapping")
    items: HeaderItems = []
    for name, value in headers.items():
        if not isinstance(name, str):
            raise invalid("header names must be str")
        if value is None:
            items.append((name, None))
            continue
        if not isinstance(value, str | list | tuple):
            raise invalid("header values must be str, a list of str, or None")
        for item in [value] if isinstance(value, str) else value:
            if not isinstance(item, str):
                raise invalid("header values must be str")
            try:
                items.append((name, item.encode("latin-1")))
            except UnicodeEncodeError:
                raise invalid("header value is not encodable as Latin-1") from None
    return items


def merge_headers(
    client: Iterable[tuple[str, bytes]], request: HeaderItems, sensitive: frozenset[str]
) -> tuple[list[tuple[str, bytes]], list[tuple[str, bytes]]]:
    """(headers sent anywhere, client headers that stay on the base origin). Names ignore case."""
    overridden = {name.lower() for name, _ in request}
    plain: list[tuple[str, bytes]] = []
    scoped: list[tuple[str, bytes]] = []
    for name, value in client:
        if name.lower() not in overridden:
            (scoped if name.lower() in sensitive else plain).append((name, value))
    plain += [(name, value) for name, value in request if value is not None]
    return plain, scoped


def list_style(value: object) -> str:
    if value not in LIST_STYLES:
        raise invalid("list_style must be 'repeat', 'brackets' or 'indices'")
    return str(value)


def response_type(value: object) -> str:
    if value not in RESPONSE_TYPES:
        raise invalid("response_type must be 'json', 'text', 'bytes' or 'stream'")
    return str(value)


def max_body_size(value: object) -> int | None | Unset:
    if value is None or value is UNSET:
        return value
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid("max_body_size must be an integer or None")
    if not 0 <= value <= _U64_MAX:
        raise invalid("max_body_size must be between 0 and 2**64 - 1")
    return value


type StatusRule = Callable[[int], object]


def validate_status(value: object) -> StatusRule | None:
    if value is not None and not callable(value):
        raise invalid("validate_status must be callable or None")
    return value


def timeout(value: object, name: str = "timeout") -> Timeout:
    if value is None or value is UNSET:
        return value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise invalid(f"{name} must be a number or None")
    try:
        finite = math.isfinite(value)  # OverflowError for an int too large for a float
    except OverflowError:
        finite = False
    if not finite or not 0 < value <= MAX_TIMEOUT:
        raise invalid(f"{name} must be greater than 0 and at most {MAX_TIMEOUT:g} seconds")
    return float(value)


def flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise invalid(f"{name} must be True or False")
    return value


def max_redirects(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2**32 - 1:
        raise invalid("max_redirects must be an integer of at least 0")
    return value


def count(value: object, name: str, least: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= 2**31:
        raise invalid(f"{name} must be an integer from {least} to 2**31")
    return value


def pool(max_requests: object, max_idle: object, idle_timeout: object, reuse: object) -> tuple[int, int, float | None]:
    """The engine's constructor arguments."""
    most = count(max_requests, "max_requests", 1)
    idle = count(max_idle, "max_idle_per_host", 0)
    expiry = timeout(idle_timeout, "idle_timeout")
    if expiry is UNSET:
        raise invalid("idle_timeout must be a number or None")
    return most, idle if flag(reuse, "reuse_connections") else 0, expiry


def sensitive_headers(value: object) -> frozenset[str]:
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise invalid("sensitive_headers must be a collection of header names")
    names = list(value)
    if not all(isinstance(n, str) for n in names):
        raise invalid("sensitive header names must be str")
    return frozenset(n.lower() for n in names)


@dataclass(frozen=True)
class Settings:
    """A client's defaults, copied and checked at construction so later mutation cannot reach them."""

    base_url: str | None = None
    headers: tuple[tuple[str, bytes], ...] = ()
    params: Mapping[str, object] = field(default_factory=dict)
    list_style: str = "repeat"
    sensitive: frozenset[str] = CREDENTIAL_HEADERS
    response_type: str = "json"
    max_body_size: int | None | Unset = UNSET
    validate_status: StatusRule | None = None
    receive_error_body: bool = True
    timeout: Timeout = UNSET
    connect_timeout: Timeout = UNSET
    send_timeout: Timeout = UNSET
    receive_timeout: Timeout = UNSET
    follow_redirects: bool = True
    max_redirects: int = 5
    allow_https_downgrade: bool = False
    allow_cross_origin_auth: bool = False


def settings(
    base: object,
    headers: object,
    params: object,
    style: object,
    sensitive: object,
    kind: object,
    limit: object,
    rule: object,
    error_body: object,
    total: object,
    connect: object,
    send: object,
    receive: object,
    follow: object,
    most: object,
    downgrade: object,
    cross_origin: object,
) -> Settings:
    if params is not None and not isinstance(params, Mapping):
        raise invalid("params must be a mapping")
    return Settings(
        base_url=base_url(base),
        headers=tuple((n, v) for n, v in header_items(headers) if v is not None),
        params=copy.deepcopy(dict(params or {})),
        list_style=list_style(style),
        sensitive=CREDENTIAL_HEADERS | sensitive_headers(sensitive),
        response_type=response_type(kind),
        max_body_size=max_body_size(limit),
        validate_status=validate_status(rule),
        receive_error_body=flag(error_body, "receive_error_body"),
        timeout=timeout(total),
        connect_timeout=timeout(connect, "connect_timeout"),
        send_timeout=timeout(send, "send_timeout"),
        receive_timeout=timeout(receive, "receive_timeout"),
        follow_redirects=flag(follow, "follow_redirects"),
        max_redirects=max_redirects(most),
        allow_https_downgrade=flag(downgrade, "allow_https_downgrade"),
        allow_cross_origin_auth=flag(cross_origin, "allow_cross_origin_auth"),
    )
