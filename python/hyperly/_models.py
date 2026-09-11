from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from email.message import Message
from urllib.parse import urlsplit

from hyperly import _native


class Headers(Mapping[str, str]):
    """Read-only, case-insensitive multi-value header mapping."""

    __slots__ = ("_names", "_values")

    def __init__(self, pairs: Iterable[tuple[str, str]]) -> None:
        names: dict[str, str] = {}  # lowercase -> first-seen casing
        values: dict[str, list[str]] = {}
        for name, value in pairs:
            key = name.lower()
            names.setdefault(key, name)
            values.setdefault(key, []).append(value)
        self._names = names
        self._values = values

    def __getitem__(self, name: str) -> str:
        return ", ".join(self._values[name.lower()])

    def get_all(self, name: str) -> list[str]:
        return list(self._values.get(name.lower(), ()))

    def __iter__(self) -> Iterator[str]:
        return iter(self._names.values())

    def __len__(self) -> int:
        return len(self._names)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.lower() in self._values

    def __repr__(self) -> str:
        return f"Headers({[(self._names[k], v) for k, vs in self._values.items() for v in vs]!r})"


def _without_query(url: str) -> str:
    """For `repr`: no user info, query or fragment."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"


@dataclass(frozen=True, slots=True, repr=False)
class Request:
    method: str
    url: str
    headers: Headers
    content: bytes | None

    def __repr__(self) -> str:
        return f"Request({self.method} {_without_query(self.url)})"


@dataclass(frozen=True, slots=True, repr=False)
class Redirect:
    status_code: int
    url: str
    location: str

    def __repr__(self) -> str:
        return f"Redirect({self.status_code} {_without_query(self.url)} -> {_without_query(self.location)})"


def decoding_error(detail: str, url: str) -> _native.DecodingError:
    host = urlsplit(url).hostname
    message = f"decoding error for host {host!r}: {detail}"
    e = _native.DecodingError(message)
    e.category, e.host, e.message = "decoding", host, message
    return e


def status_error(response: Response) -> _native.StatusError:
    host = urlsplit(response.url).hostname
    message = f"status error for host {host!r}: {response.status_code}"
    e = _native.StatusError(message)
    e.category, e.host, e.message = "status", host, message
    e.request, e.response = response.request, response
    return e


@dataclass(frozen=True, slots=True, repr=False)
class Response:
    status_code: int
    reason_phrase: str
    headers: Headers
    content: bytes
    url: str
    elapsed: timedelta
    request: Request
    history: tuple[Redirect, ...] = ()
    response_type: str = "json"
    status_rule: Callable[[int], object] | None = field(default=None, compare=False)

    def raise_for_status(self) -> None:
        """Raise `StatusError` if the request's status rule, or else 2xx, rejects the status."""
        ok = self.status_rule(self.status_code) if self.status_rule else 200 <= self.status_code < 300
        if not ok:
            raise status_error(self)

    def _content_type(self) -> Message:
        message = Message()
        values = self.headers.get_all("content-type")
        if values:
            message["content-type"] = values[0]
        return message

    @property
    def encoding(self) -> str:
        return self._content_type().get_content_charset() or "utf-8"

    @property
    def text(self) -> str:
        try:
            return self.content.decode(self.encoding, errors="replace")
        except (LookupError, UnicodeError):  # unknown, or not a text codec
            return self.content.decode("utf-8", errors="replace")

    def json(self) -> object:
        """The decoded body; `None` when it is empty."""
        if not self.content:
            return None
        try:
            value: object = json.loads(self.content.decode(self.encoding).removeprefix("\ufeff"))
        except (LookupError, ValueError, RecursionError):
            raise decoding_error("the body is not valid JSON", self.url) from None
        return value

    @property
    def data(self) -> object:
        """The body in the form chosen by `response_type`."""
        if self.response_type == "bytes":
            return self.content
        if self.response_type == "text":
            return self.text
        if not self.content:
            return None
        message = self._content_type()
        kind = message.get_content_type() if "content-type" in message else ""
        if kind == "application/json" or kind.endswith("+json"):
            return self.json()
        return self.text

    def __repr__(self) -> str:
        return f"Response({self.status_code} {_without_query(self.url)})"
