from __future__ import annotations

import codecs
import json
from collections.abc import AsyncIterator, Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from email.message import Message
from urllib.parse import urlsplit

from hyperly import _native
from hyperly._config import DEFAULT_MAX_BODY_SIZE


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


def stream_error(detail: str) -> _native.StreamError:
    message = f"stream error: {detail}"
    e = _native.StreamError(message)
    e.category, e.host, e.message = "stream", None, message
    return e


def text_decoder(encoding: str) -> codecs.IncrementalDecoder:
    """Incremental, replacing bad bytes; UTF-8 for a charset that is unknown or not text."""
    try:
        b"a".decode(encoding, errors="replace")  # refuses non-text codecs such as base64
        return codecs.getincrementaldecoder(encoding)(errors="replace")
    except (LookupError, UnicodeError):
        return codecs.getincrementaldecoder("utf-8")(errors="replace")


class Lines:
    """Splits text at newlines (a preceding `\\r` is dropped). A line may not exceed `limit`."""

    def __init__(self, limit: int, response: Response | None = None) -> None:
        self._limit = limit
        self._response = response
        self._parts: list[str] = []
        self._size = 0

    def _line(self) -> str:
        line = "".join(self._parts)
        self._parts, self._size = [], 0
        return line

    def feed(self, text: str) -> list[str]:
        *whole, rest = text.split("\n")
        done = []
        for piece in whole:
            self._parts.append(piece)
            done.append(self._line().removesuffix("\r"))
        if rest:
            self._parts.append(rest)
            self._size += len(rest)
            if self._size > self._limit:
                response = self._response
                host = urlsplit(response.url).hostname if response else None
                where = f" for host {host!r}" if host else ""
                message = f"body_too_large error{where}: a line exceeds the size limit"
                e = _native.BodyTooLargeError(message)
                e.category, e.host, e.message = "body_too_large", host, message
                if response:
                    e.request, e.response = response.request, response
                raise e
        return done

    def finish(self) -> list[str]:
        return [self._line()] if self._parts else []


class BodyStream:
    """An unread response body, delivered once. `data` of a streamed response."""

    def __init__(
        self,
        handle: _native.ResponseHandle,
        limit: int | None,
        request: Request,
        is_async: bool,
        cancelled: Callable[[], _native.HyperlyError] | None = None,
    ) -> None:
        self._handle = handle
        self._cancelled = cancelled  # builds the error for a read the token ended
        self._limit = limit
        self._request = request
        self._is_async = is_async
        self._state = "open"  # -> consuming -> consumed, or closed

    def _start(self, is_async: bool) -> None:
        if is_async != self._is_async:
            raise stream_error("use aiter_* on an async response and iter_* on a sync one")
        if self._state != "open":
            raise stream_error(f"the body is already {self._state}")
        self._state = "consuming"

    def __iter__(self) -> Iterator[bytes]:
        self._start(is_async=False)
        return self._pieces()

    def __aiter__(self) -> AsyncIterator[bytes]:
        self._start(is_async=True)
        return self._apieces()

    def _pieces(self) -> Iterator[bytes]:
        while True:
            if self._state == "closed":
                raise stream_error("the stream was closed")
            try:
                piece = self._handle.read_chunk(self._limit)
            except _native.HyperlyError as e:
                if self._cancelled is not None and isinstance(e, _native.RequestCancelled):
                    e = self._cancelled()
                e.request = self._request
                self.close()
                raise e from None
            if piece is None:
                self._state = "consumed"
                return
            yield piece

    async def _apieces(self) -> AsyncIterator[bytes]:
        while True:
            if self._state == "closed":
                raise stream_error("the stream was closed")
            try:
                piece = await self._handle.read_chunk_async(self._limit)
            except _native.HyperlyError as e:
                if self._cancelled is not None and isinstance(e, _native.RequestCancelled):
                    e = self._cancelled()
                e.request = self._request
                self.close()
                raise e from None
            except BaseException:  # cancelled: the read is gone, so the body cannot be resumed
                self.close()
                raise
            if piece is None:
                self._state = "consumed"
                return
            yield piece

    def close(self) -> None:
        """Release the connection. Safe to call more than once."""
        if self._state != "consumed":
            self._state = "closed"
        self._handle.close()


@dataclass(frozen=True, slots=True, repr=False)
class Response:
    status_code: int
    reason_phrase: str
    headers: Headers
    _buffered: bytes | None  # None for a streamed response; read `content`
    url: str
    elapsed: timedelta
    request: Request
    history: tuple[Redirect, ...] = ()
    _response_type: str = "json"
    _status_rule: Callable[[int], object] | None = field(default=None, compare=False)
    _stream: BodyStream | None = field(default=None, compare=False)

    @property
    def content(self) -> bytes:
        if self._buffered is None:
            raise stream_error("this response is streamed; read it with iter_bytes or aiter_bytes")
        return self._buffered

    def iter_bytes(self) -> Iterator[bytes]:
        if self._stream is not None:
            return iter(self._stream)
        return iter([self.content] if self.content else [])

    def aiter_bytes(self) -> AsyncIterator[bytes]:
        if self._stream is not None:
            return aiter(self._stream)

        async def whole() -> AsyncIterator[bytes]:
            if self.content:
                yield self.content

        return whole()

    def iter_text(self) -> Iterator[str]:
        decoder = text_decoder(self.encoding)
        for piece in self.iter_bytes():
            if text := decoder.decode(piece):
                yield text
        if tail := decoder.decode(b"", True):
            yield tail

    async def aiter_text(self) -> AsyncIterator[str]:
        decoder = text_decoder(self.encoding)
        async for piece in self.aiter_bytes():
            if text := decoder.decode(piece):
                yield text
        if tail := decoder.decode(b"", True):
            yield tail

    def iter_lines(self) -> Iterator[str]:
        lines = Lines(DEFAULT_MAX_BODY_SIZE, self)
        for text in self.iter_text():
            yield from lines.feed(text)
        yield from lines.finish()

    async def aiter_lines(self) -> AsyncIterator[str]:
        lines = Lines(DEFAULT_MAX_BODY_SIZE, self)
        async for text in self.aiter_text():
            for line in lines.feed(text):
                yield line
        for line in lines.finish():
            yield line

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()

    async def aclose(self) -> None:
        self.close()

    def raise_for_status(self) -> None:
        """Raise `StatusError` if the request's status rule, or else 2xx, rejects the status."""
        ok = self._status_rule(self.status_code) if self._status_rule else 200 <= self.status_code < 300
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
            error = decoding_error("the body is not valid JSON", self.url)
            error.request, error.response = self.request, self
            raise error from None
        return value

    @property
    def data(self) -> object:
        """The body in the form chosen by `response_type`; the stream itself for "stream"."""
        if self._stream is not None:
            return self._stream
        if self._response_type == "bytes":
            return self.content
        if self._response_type == "text":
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
