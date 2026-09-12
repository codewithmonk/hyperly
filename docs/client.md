# Client behaviour reference

Applies to `Client` and `AsyncClient` alike. Not for untrusted URLs: SSRF protection is a later feature.

## Methods
`get`, `post`, `put`, `patch`, `delete`, `head`, `options`, and `request(method, url)` for any method name. Method names are sent exactly as written; an empty name or one with spaces raises `InvalidRequestError` before anything is sent.

## URLs
`Client(base_url="https://host/api")` makes relative URLs work. A base URL must be absolute `http` or `https` with no query or fragment.

| Request URL | Sent to (base `https://host/api`) |
|---|---|
| `users` or `/users` | `https://host/api/users` |
| `""` | `https://host/api` |
| `?q=1` | `https://host/api?q=1` |
| `https://other/x` | `https://other/x` |
| `//other/x` | `https://other/x` (another host, base's scheme) |

Dot segments are resolved as in any URL, so `../x` can leave the base path. Without a base URL, a relative URL raises `InvalidRequestError`. `user:password@` in a URL becomes a Basic `Authorization` header unless the request sets `Authorization` itself.

## Bodies
Pass at most one, with any method.

| Argument | Sends | Default `Content-Type` |
|---|---|---|
| `content=` | bytes | `application/octet-stream` |
| `text=` | UTF-8 text | `text/plain; charset=utf-8` |
| `json=` | compact JSON; `json=None` sends `null` | `application/json` |
| `data=` | form fields, serialized like query parameters (below) | `application/x-www-form-urlencoded` |

A `Content-Type` header you set wins. Without a body, none is added. Two body arguments, a wrong type or a value that is not valid JSON (including NaN) raise before sending: `InvalidRequestError`, or its subclass `EncodingError` for encoding problems.

## Defaults and merging
`headers`, `params`, `list_style` and `sensitive_headers` can be set on the client and per request. The client copies them when it is created; a request never changes them.

| Setting | Request beats client by | Remove a client default with |
|---|---|---|
| headers | name, ignoring case; all client values for that name are replaced | `{"Name": None}` |
| params | parameter name; a query already in the URL sits between the two | `{"name": None}` (also removes it from the URL) |
| list_style | the whole value | |
| sensitive_headers | adding to the client's names | |

Query order is client defaults, then the URL's own query, then request parameters. A URL is sent exactly as written when there are no parameters to merge. In a URL query, `f[x]` belongs to the parameter `f`.

A header value may be a list to send the header several times. Names must be valid tokens and values Latin-1 without line breaks or NUL, else `InvalidRequestError` before sending.

## Query and form values

| Value | Sent as |
|---|---|
| `str`, `int`, `float` | as written |
| `True`, `False` | `true`, `false` |
| `None`, empty list | nothing (also inside lists and dictionaries) |
| list or tuple | `list_style="repeat"`: `t=a&t=b` (default); `"brackets"`: `t[]=a&t[]=b`; `"indices"`: `t[0]=a&t[1]=b` |
| dictionary | `filter[name]=x` |
| anything else | `InvalidRequestError` (`EncodingError` for form fields) |

Names and values are percent-encoded; a space becomes `+`.

## Credentials and the base URL
With a `base_url`, client-level `Authorization`, `Cookie`, `Proxy-Authorization` and any `sensitive_headers` go only to that origin (scheme, host and port). Headers set on the request go wherever it goes. **Without a `base_url` there is no home origin, so client-level headers, credentials included, go to every URL you request.** Credentials written in a URL win over a client-level `Authorization`.

## Responses

| Attribute | Value |
|---|---|
| `status_code`, `reason_phrase` | status and its text (the server's own phrase if it sends a non-standard one) |
| `headers` | case-insensitive; `get_all(name)` for repeated headers |
| `content`, `text`, `json()` | bytes; text decoded with the declared charset (UTF-8 otherwise, bad bytes replaced); decoded JSON |
| `data` | chosen by `response_type`: `"json"` (default) gives decoded JSON for a JSON content type and text otherwise; `"text"`; `"bytes"`; `"stream"` |
| `url` | final URL, without `user:password@` |
| `elapsed` | from the call to the end of the body (to the headers for a stream) |
| `request` | `method`, `url`, `headers`, `content` of what was sent |
| `history` | redirect hops, oldest first |

Invalid JSON does not fail the request: `DecodingError` is raised only when `json()` or `data` is read. `repr` of a request or response shows no query, user info or header values.

`response_type` and `max_body_size` (64 MiB by default, `None` for no limit) can be set on the client or per request.

### Empty bodies
204, 205, 304, HEAD and zero-length responses never raise:

| `content` | `text` | `json()` | `data`: json / text / bytes |
|---|---|---|---|
| `b""` | `""` | `None` | `None` / `""` / `b""` |

### Compression
`gzip`, `deflate`, `br` and `zstd` are requested and decompressed automatically; `Content-Encoding` and `Content-Length` are then removed from the headers. The body limit counts **decompressed** bytes. There is no compression-ratio limit.

- To get the body as sent, set `Accept-Encoding` yourself (client or request). HEAD responses always keep their headers as sent. Both use a separate set of connections.
- Several encodings (`gzip, br`) or an unknown one are passed through undecoded.
- Truncated or invalid data raises `DecodingError`, never a short body. A format without a checksum cannot reveal every damaged byte (zstd frames without one are accepted).
- A zstd body can make the decoder reserve a large window (up to 128 MiB).

## Status codes
Nothing is raised for a 404 or 500 by default (a deliberate difference from Dio). Two ways to make a status an error:

- `response.raise_for_status()` raises `StatusError` for any status outside 200–299, or by the request's rule if it had one.
- `validate_status=lambda status: status < 500` (client or request; `None` on a request turns the client's rule off) raises as soon as the headers arrive. The rule alone decides.

The error carries `request` and `response`. With `receive_error_body=False` the error body is not downloaded and `response.content` is empty. It is also empty if the body is over `max_body_size` or cannot be decompressed. An exception raised by your rule reaches you unchanged.

## Errors

```text
HyperlyError
├── InvalidRequestError        bad argument, nothing was sent
│   └── EncodingError          a body or form value that cannot be encoded
├── BodyTooLargeError
├── DecodingError              damaged compressed data, or invalid JSON when read
├── StatusError
├── RedirectError              carries `history`
├── StreamError                reading a stream twice or after closing
├── ClientClosedError
├── RequestCancelled           a `CancelToken` stopped the call; outside TransportError and TimeoutError
└── TransportError
    ├── DnsError
    ├── ConnectError
    │   └── TlsError           certificate or handshake failure
    └── TimeoutError           also the builtin TimeoutError
        ├── ConnectTimeout
        ├── SendTimeout
        ├── ReceiveTimeout
        └── DeadlineExceeded
```

Every error has `category`, `host`, `message`, `request` and `response` (`None` where there is none). Messages and `repr` never contain credentials, query values or header values; the attached `request` and `response` objects do hold headers and URL, for you to read deliberately.

## Timeouts
Four limits, in seconds, on the client or per request. Setting one leaves the others as they are; `None` turns one off.

| Setting | Starts | Stops | Measures | Error | Default |
|---|---|---|---|---|---|
| `connect_timeout` | a new connection is needed | connected, TLS done | elapsed time | `ConnectTimeout` | off |
| `send_timeout` | the connection starts taking the body | the last of the body is handed over, or a response arrives | time without progress | `SendTimeout` | off |
| `receive_timeout` | the request is handed over | the body is complete | time without progress | `ReceiveTimeout` | off |
| `timeout` (total) | the call | the body is complete | elapsed time | `DeadlineExceeded` | 30 s |

All four errors are subclasses of `hyperly.TimeoutError` (and the builtin `TimeoutError`).

- **Send limit blind spot:** only data handed to the HTTP stack is visible. A few MB sit in library and system buffers, so a server that stops reading a body smaller than that is reported by `receive_timeout` or the total deadline, not `SendTimeout`. A request without a body has no send phase.
- A reused connection has no connect phase.
- The limits are checked about every 50 ms.
- Once the total deadline has passed, the next body read raises `DeadlineExceeded`, even if the data has already arrived.

## Redirects
301, 302, 303, 307 and 308 are **followed by default**, up to 5 times (this changes 001, which never followed). `follow_redirects=False` returns the 3xx with its `Location`. `max_redirects` sets the limit. Both can be set on the client or per request. `response.history` lists each hop (`status_code`, `url`, `location`); `response.url` is where it ended and `response.request` is what you asked for.

| Status | Method | Body |
|---|---|---|
| 303 | becomes GET (HEAD stays HEAD) | dropped, with the headers describing it |
| 301, 302 | POST becomes GET, others unchanged | dropped only for POST |
| 307, 308 | unchanged | sent again |

`RedirectError` (with `history`) is raised for too many redirects, a missing or unusable `Location`, or an `https` to `http` redirect (allow with `allow_https_downgrade=True`).

**When a hop changes origin** (scheme, host or port), `Authorization`, `Cookie`, `Proxy-Authorization` and your `sensitive_headers` are removed and stay removed, unless `allow_cross_origin_auth=True`. That switch covers headers you set on the request, and client headers only when there is no `base_url`: with one, client-level credentials never leave its origin. A `Host` header you set is dropped on every hop, no `Referer` is added, and user info in `Location` is ignored.

> **Warning:** a 307 or 308 sends the request **body** to the new origin too, even if it holds a password or token. For such requests, use `follow_redirects=False`.

Connect, send and receive limits start fresh on each hop; `timeout` covers them all. The status rule sees only the final response.

## Streaming
```text
with client.stream("GET", url) as response:        # async with ... on AsyncClient
    for piece in response.iter_bytes():           # async for piece in response.aiter_bytes()
        ...
```
Status and headers are there before the body. Read it once with `iter_bytes`, `iter_text` or `iter_lines` (`aiter_*` on async), or by iterating `response.data`. Lines end at `\n` (a preceding `\r` is dropped); one line may not exceed 64 MiB. A slow reader slows the server down.

- Leaving the block releases the connection. `response_type="stream"` without a block works too: then **you must call `close()` (`await aclose()`)**, or read to the end.
- Reading a stream twice, after closing, or with the wrong kind of iterator raises `StreamError`, as do `content`, `text` and `json()` on a streamed response.
- A connection lost midway raises an error; the stream never just ends short.

Defaults differ from buffered requests, because streams can be long:

| | buffered | stream |
|---|---|---|
| `timeout` (total) | 30 s | off |
| `connect_timeout`, `receive_timeout` | off | 30 s |
| `max_body_size` | 64 MiB | off |

A value you set applies to both. Time you spend between pieces does not count toward `receive_timeout`. With a status rule, a rejected status raises on entering the block, with the error body read (up to 64 MiB). `raise_for_status()` inside the block reads nothing.

Memory stays flat for plain, gzip, deflate, brotli and zstd streams (tested with 1 GiB). The exception is a zstd stream declaring a window over 8 MiB, which HTTP servers must not do (RFC 9659): it can need up to 128 MiB.

## Connections and closing
Connections are reused. A request that starts just before the previous connection is back in the pool can open a spare connection, which is then kept too, so there can be a few more connections than requests in progress. These are set on the client only:

| Setting | Default | Meaning |
|---|---|---|
| `max_requests` | 100 | requests in progress at once, across all hosts; others wait |
| `max_idle_per_host` | 16 | idle connections kept per host |
| `idle_timeout` | 30 s | how long an idle connection is kept (`None`: no expiry) |
| `reuse_connections` | `True` | `False` opens a new connection every time |

A request holds its slot until its body is read, or, for a stream, until it is closed or read to the end; redirect hops share it. Waiting for a slot counts toward `connect_timeout` and `timeout`. **If you turn both off and every slot is held by an open stream, further requests wait forever.** The number of waiting requests is not capped.

HEAD requests and requests with your own `Accept-Encoding` use a second set of connections, so the idle maximum applies to each set. A request that failed on a connection the server had just closed is not silently sent again if it may already have reached the server.

`close()` / `aclose()` (or leaving `with` / `async with`) refuses new requests with `ClientClosedError`, fails those waiting for a slot at once, and lets requests and streams already in progress finish.

```python
import hyperly

with hyperly.Client(base_url="http://127.0.0.1:8000/api", headers={"Accept": "application/json"}) as client:
    client.post("items", json={"name": "a"})
    client.get("items", params={"tag": ["x", "y"], "page": 2}, headers={"X-Request-ID": "1"})
    client.request("PROPFIND", "items")
```

## Cancellation

```python
token = hyperly.CancelToken()
threading.Timer(2, token.cancel, args=("user left",)).start()
try:
    client.get(url, cancel_token=token)
except hyperly.RequestCancelled as e:
    print(e.reason)      # "user left"
```

A `CancelToken` stops every request it is passed to, in any phase: waiting for a slot, name lookup, connect, TLS, sending, waiting for headers, redirects, and while the body is read. One token can govern many requests, on many clients, threads and event loops (`test_cancel_shared.py`). `cancel(reason=None)` never blocks or raises, may be called from any thread, and is idempotent: the first reason is kept. A token cannot be reset; once cancelled, every later request with it fails at once, before any network use (`test_cancel_token.py`). `is_cancelled`, `reason` (`None` while live), `raise_if_cancelled()`, `wait(timeout)` and `await wait_async()` let your own code follow the token.

**The error.** `RequestCancelled` carries `reason`, `request`, and `response` only when the final response's status and headers had arrived (then with an empty body and no history; a cancel between redirect hops attaches nothing). Its message and `repr` never contain the reason, credentials or query values (`test_cancel_errors.py`). It is not a `TransportError` or a `TimeoutError`: a cancel is never reported as a timeout, and a timeout or connection failure is never reported as a cancel.

**Which outcome you get**, first match wins (the one definition, in the 003 data model):

1. the asyncio task was cancelled: `asyncio.CancelledError`. Cancelling the task is not the same as cancelling the token: it leaves the token live and is never wrapped (`test_cancel_task.py`);
2. Ctrl-C ended a blocked sync call on the main thread: `KeyboardInterrupt`, or whatever your own handler raised; a handler that does not raise leaves the call running (`test_cancel_sync.py`);
3. a time limit had been seen to pass: that timeout error;
4. the token was cancelled before the call returned: `RequestCancelled`. A call has returned once its last check has run, so a response that completed a moment before `cancel()` is discarded if the call had not returned yet (`test_cancel_race.py`, `test_cancel_final_check.py`);
5. otherwise the result as without a token. Cancelling after a call has returned changes nothing; the response stays usable (`test_cancel_shared.py`).

**Streams.** A cancel while a read is blocked ends it within 100 ms. A cancel while nobody is reading closes the connection and frees the slot at once, and the next read raises `RequestCancelled`. `close()` still wins over a later read and raises `StreamError`. A body that was only partly received is never reused for another request, and on HTTP/2 only the cancelled stream stops (`test_cancel_body.py`).

**Speed and threads.** Every phase ends within 100 ms of `cancel()` (`test_cancel_phases.py`). The sync client waits with the GIL released and looks at signals every 50 ms; Ctrl-C ends a blocked call within 100 ms on Linux and macOS, and within 250 ms on Windows (`test_cancel_sync.py`). On the async client, each ended call needs a moment on the event loop like any completion, so cancelling about a thousand requests at once can pause the loop for tens of milliseconds (26 to 175 ms measured on Linux; feature 002's own burst of a thousand failures measured 73 to 94 ms). A thousand cancels stay under 50 ms, or cost no more than a thousand failures do on a slower machine; a hundred stay under 50 ms (`test_cancel_burst.py`). Cancel in batches if that matters.

**What cancellation cannot undo.**

- **Stalled upload.** If the server has stopped reading a large upload, the call returns and the slot is freed at once and the request body is released from memory, but the connection stays open until the operating system gives up: about 30 s on Linux; on macOS and Windows no release was seen within 600 s, so no bound is promised there (`test_cancel_leaks.py`, the probe in `scripts/probe_stalled_upload.py`). The same holds after `SendTimeout` and `DeadlineExceeded` from the timeouts above. If that matters, bound it outside Hyperly: idle or request timeouts on the server, or a proxy in front of it that closes stalled uploads.
- **Name lookups.** The system's name lookup cannot be stopped. The call and slot return at once; the lookup's thread finishes on its own. The runtime's helper pool has room for 512 such threads; beyond that new lookups wait for one to end.
- **Data already delivered.** Data the server sent before it noticed the close is not recalled, and no size limit is promised for it. Hyperly reads no more of the request body after `cancel()` returns.

**Differences from Dio.** One token for any number of requests and a distinct error type rather than a flag on a generic error; the reason can be any object; there is no callback list, so wait on the token instead; a cancelled token stays cancelled; the reason is never part of the message.
