# Feature Specification: Core Client Behaviours

**Feature Branch**: `002-core-client`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Feature 002: core client behaviours for Hyperly. Everything a developer needs for ordinary request and response work with synchronous and asynchronous clients. Build on the engine and API from feature 001; do not redesign it. Context: product spec sections 2.1, 2.2, 2.8 to 2.14 and priority P0; addenda A-11, A-12, A-19."

Every behaviour in this document applies to both the synchronous and the asynchronous client unless it says otherwise.

## Clarifications

### Session 2026-12-10

- Q: When a 307 or 308 redirect points to a different site, should the request body be resent there? → A: Yes, follow and resend the body, as browsers and Dio do; credential headers are still removed.
- Q: What does the pool limit of 100 cap, open connections or requests running at once? → A: Requests in progress per client, across all hosts; a stream holds its slot until closed.
- Q: Which statuses does `raise_for_status()` raise for? → A: Any status outside 200–299, as one status error type carrying the code; a request's own status rule takes precedence.
- Q: If the URL already has a query key that parameters also set, what is sent? → A: Replace by key: request parameters override the URL's value, and a client default never overrides a key already in the URL.
- Q: Do the connect, send and receive timeouts start fresh on each redirect hop? → A: Yes, fresh on each hop; only the total deadline spans all hops.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Send any request, with a body (Priority: P1)

A developer calls an API with whatever method it needs (GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS, or a custom one such as PROPFIND), using a full URL or a path relative to a base URL set once on the client, and sends bytes, text, JSON or form fields as the body.

**Why this priority**: Feature 001 can only fetch. Without this, Hyperly cannot be used against a real API.

**Independent Test**: Against a local test server that echoes what it received, send each method and each body kind and compare method, URL, content type and body bytes.

**Acceptance Scenarios**:

1. **Given** a client, **When** the developer calls any of the seven named methods or the generic request call with a custom method, **Then** the server receives exactly that method and a response is returned.
2. **Given** a client with a base URL of `https://host/api`, **When** the developer requests `/users` or `users`, **Then** both reach `https://host/api/users`.
3. **Given** a client with a base URL, **When** the developer requests an absolute URL, **Then** the base URL is ignored.
4. **Given** a JSON value, form fields, text or bytes as the body, **When** the request is sent, **Then** the server receives the correctly encoded body with the matching default content type.
5. **Given** two body kinds in one call, or a value that cannot be encoded as JSON, **When** the developer makes the call, **Then** it fails with a clear error before anything is sent.

---

### User Story 2 - Set defaults once, override per request (Priority: P1)

A developer sets headers, query parameters and other options on the client and overrides or removes them for individual requests, with predictable merging.

**Why this priority**: Real integrations repeat the same headers and parameters on every call; surprising merges cause security and correctness bugs.

**Independent Test**: Configure a client with defaults, send requests with overlapping and removing overrides, and compare what the echo server received with a published merge table.

**Acceptance Scenarios**:

1. **Given** a client default header and a request header with the same name in different casing, **When** the request is sent, **Then** only the request's value is sent.
2. **Given** client default query parameters and request parameters, **When** the request is sent, **Then** keys are combined and the request's values replace the client's for the same key.
3. **Given** a default header or parameter, **When** the request sets that name to `None`, **Then** it is not sent.
4. **Given** a header with several values, **When** it is sent or received, **Then** each value is preserved and can be read individually; lookup ignores casing.
5. **Given** parameters containing a list, a boolean, `None`, a number and text with reserved characters, **When** the URL is built, **Then** it matches the documented serialization exactly.
6. **Given** a chosen list style (repeated keys, brackets or indexed), **When** a list parameter is sent, **Then** that style is used.
7. **Given** one request that overrides a setting, **When** a later request is made, **Then** the client's defaults are unchanged.

---

### User Story 3 - Read the response in the form needed (Priority: P1)

A developer reads the status, headers and body as bytes, text or decoded JSON, and can see the final URL, how long the request took, what was requested and which redirects happened.

**Why this priority**: Reading the answer is the other half of every request.

**Independent Test**: Serve known JSON, text, binary and empty responses and check every response attribute.

**Acceptance Scenarios**:

1. **Given** a JSON response, **When** the developer reads it, **Then** bytes, text and decoded JSON are all available and `data` holds the form selected by the response type.
2. **Given** a text response with a declared character set, **When** read as text, **Then** it is decoded with that character set.
3. **Given** a 204, 205, 304, HEAD or zero-length 200 response, **When** each accessor is read, **Then** it returns the value in the empty-body table (FR-018) and none of them raises.
4. **Given** a non-empty body that is not valid JSON, **When** JSON is requested, **Then** a decoding error is raised that still gives access to the response.
5. **Given** any response, **When** inspected, **Then** status code, status text, headers, final URL, elapsed time, the originating request and the redirect history are available.

---

### User Story 4 - Tell failures apart (Priority: P1)

A developer decides which statuses count as success and catches each kind of failure separately, reading the server's error body when there is one.

**Why this priority**: Error handling is part of every production call, and later features (retry, interceptors) depend on these distinctions.

**Independent Test**: Provoke each failure kind against local fixtures and assert the error type, its context and, for status errors, the body.

**Acceptance Scenarios**:

1. **Given** no status rule, **When** a 404 or 500 arrives, **Then** it is returned as a response; **given** a custom rule, the rule alone decides whether it is returned or raised.
2. **Given** no status rule and a 3xx, 4xx or 5xx response, **When** `raise_for_status()` is called, **Then** a status error is raised; for a 2xx it is not.
3. **Given** a status error, **When** caught, **Then** the status, headers and (unless disabled) the error body are readable.
4. **Given** error bodies disabled, **When** a status error is raised, **Then** the body is not downloaded and the connection is released.
5. **Given** a name that does not resolve, a refused connection, an untrusted certificate, a redirect loop, a bad argument and a bad status, **When** each occurs, **Then** each raises a different error type under one common base.
6. **Given** any error, **When** its message is read or logged, **Then** it contains no credentials, query values or header values.
7. **Given** code written for feature 001, **When** run unchanged against this release, **Then** the error types it catches still match the same failures (see the one documented exception in Assumptions).

---

### User Story 5 - Bound each phase of a request (Priority: P2)

A developer limits connecting, sending, receiving and the whole request separately, on the client or per request, and knows which limit was hit.

**Why this priority**: Feature 001's single timeout already prevents hangs; separate limits are needed for slow uploads and long responses.

**Independent Test**: Use fixtures that stall at each phase and assert which error is raised and when.

**Acceptance Scenarios**:

1. **Given** a server that cannot be connected to in time, **When** the connect timeout passes, **Then** a connect-timeout error is raised.
2. **Given** a body larger than the connection's buffers and a server that stops reading it, **When** the send timeout passes with no progress, **Then** a send-timeout error is raised.
3. **Given** a server that stops sending, before or during the body, **When** the receive timeout passes with no progress, **Then** a receive-timeout error is raised.
4. **Given** a body that keeps trickling, each piece within the receive timeout, **When** the total deadline passes, **Then** a deadline error is raised.
5. **Given** client timeouts, **When** a request overrides one of them, **Then** only that one changes.

---

### User Story 6 - Follow redirects safely (Priority: P2)

A developer lets redirects be followed (or turns this off), limits how many, inspects the chain, and can rely on credentials not leaking to another site.

**Why this priority**: Common in real APIs, and the most security-sensitive part of this feature.

**Independent Test**: Run two local origins that redirect to each other and record exactly what each receives.

**Acceptance Scenarios**:

1. **Given** following enabled, **When** a server redirects, **Then** the final response is returned with every hop (status, source, destination) in its history.
2. **Given** following disabled, **When** a server redirects, **Then** the 3xx response is returned with its destination readable and no further request is made.
3. **Given** more redirects than the maximum, **When** followed, **Then** a redirect error is raised that includes the history.
4. **Given** a POST, **When** redirected with 301, 302 or 303, **Then** it continues as GET with no body and no body-describing headers; with 307 or 308, method and body are kept.
5. **Given** `Authorization`, `Cookie` or `Proxy-Authorization` on a request, **When** redirected to a different origin, **Then** the other origin does not receive them.
6. **Given** an `https` request, **When** redirected to `http`, **Then** it is not followed and a redirect error says why, unless the developer explicitly allowed it.

---

### User Story 7 - Stream large responses (Priority: P2)

A developer processes a response piece by piece, with memory use independent of its size.

**Why this priority**: Required for large or open-ended responses; most calls do not need it.

**Independent Test**: Stream a body far larger than the memory budget with a slow consumer, and measure memory and how much the server was able to send.

**Acceptance Scenarios**:

1. **Given** a streaming request, **When** it starts, **Then** status and headers are available before the body has arrived.
2. **Given** a consumer that reads slowly or pauses, **When** the server keeps sending, **Then** the server is slowed down and memory stays bounded.
3. **Given** a consumer that stops early or raises, **When** the streaming block is left, **Then** the connection is released or closed.
4. **Given** a connection lost mid-stream, **When** the next piece is read, **Then** an error is raised rather than the stream ending normally.
5. **Given** a stream already consumed or closed, **When** read again, **Then** a clear error is raised.

---

### User Story 8 - Reuse connections and shut down cleanly (Priority: P3)

A developer gets connection reuse by default, can limit how many requests run at once, and can close a client knowing nothing is left behind.

**Why this priority**: Basic reuse already exists from feature 001; this adds control and guarantees.

**Independent Test**: Count server-side connections during sequential and concurrent requests, then close the client and count again.

**Acceptance Scenarios**:

1. **Given** sequential requests to one origin, **When** made on one client, **Then** they reuse the connection (at most one spare may be opened).
2. **Given** a limit of N requests, **When** more than N are started at once, **Then** at most N are in progress and the rest wait.
3. **Given** a closed client, **When** a new request is made, **Then** it fails with a clear error and no network activity.
4. **Given** a client used as a context manager, **When** the block exits, **Then** its idle connections are closed.
5. **Given** connection reuse turned off, **When** requests are made, **Then** each uses a new connection.

### Edge Cases

- A base URL with or without a trailing slash; a URL containing its own query string, which is combined with the parameters by the key rules in FR-005.
- A relative URL on a client with no base URL: a request-construction error.
- A client with a base URL sends a request to a different origin: client-level credential headers are not sent there (FR-011).
- Header names or values containing line breaks or other forbidden characters: refused before sending.
- A method name that is empty or contains spaces: refused before sending.
- A body supplied with GET or HEAD: sent as given.
- A compressed body that expands past the body limit: a body-too-large error, with memory bounded throughout.
- A HEAD response declaring a large length: no body is expected or read.
- A redirect with a missing or malformed destination, or to a non-HTTP scheme: a redirect error.
- An error body larger than the body limit: the status error is still raised, without the body.
- An unknown or wrong character set: text decoding replaces undecodable characters rather than failing.
- A server closes an idle connection just before reuse: no non-idempotent request is ever sent twice.
- A client closed while requests are in flight: handled as in FR-031.
- A status rule that raises its own exception: that exception reaches the caller and the connection is released.

## Requirements *(mandatory)*

### Functional Requirements

**Requests**

- **FR-001**: Both clients MUST offer GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS calls and a generic call that accepts any valid method name.
- **FR-002**: Requests MUST accept absolute URLs, or URLs relative to a client base URL. A relative URL is appended to the base URL's path, with exactly one slash between them. A base URL MUST be absolute `http` or `https` with no query or fragment, otherwise creating the client fails. A URL starting with `//` names another host (it takes the base URL's scheme; without a base URL it is a request-construction error), so it is treated as a different origin, never as a path. `user:password@` in a request URL becomes an `Authorization` header and is removed from the URL, unless the request sets that header itself; user info in a redirect destination is ignored.
- **FR-003**: Requests MUST accept at most one body: raw bytes, text, a JSON value, or form fields. Default content types: bytes `application/octet-stream`, text `text/plain; charset=utf-8`, JSON `application/json`, form `application/x-www-form-urlencoded`. An explicitly set content type always wins. No content type is added when there is no body. Form fields follow the value rules of FR-010, including the chosen list style.

**Configuration**

- **FR-004**: Settings MUST resolve as request, then client, then library default, identically for every kind of call.
- **FR-005**: Headers MUST merge by name ignoring case, and a request value replaces all client values for that name. Query parameters MUST merge by key, the request replacing the client's values. `None` at request level removes a client default. A query string already in the URL counts between the two: request parameters replace its values for the same key (a request `None` removes the key), and its keys replace client defaults. Keys that do not clash are combined.
- **FR-006**: Each timeout MUST be overridable on its own; overriding one leaves the others at the client's values. `None` turns that limit off.
- **FR-007**: A request MUST NOT change the client's configuration, and concurrent requests MUST NOT see each other's settings.
- **FR-008**: The merge rules MUST be published as a table and tested.

**Headers and query parameters**

- **FR-009**: Header lookup MUST ignore case; repeated headers MUST be sendable and individually readable. Original name casing is not promised. A header name that is not a valid token, or a value containing line breaks or NUL or not encodable as Latin-1, is a request-construction error raised before sending.
- **FR-010**: Query values MUST serialize as follows: text and numbers as written; booleans as `true` and `false`; `None` omits the key; lists as repeated keys by default, with bracket and indexed styles selectable; an empty list omits the key; nested mappings in bracket form (`filter[name]=x`). Any other value type is a request-construction error. Keys and values are percent-encoded. A `None` inside a list or nested mapping drops that item.
- **FR-011**: When a client has a base URL, client-level `Authorization`, `Cookie` and `Proxy-Authorization` headers, and client-level headers named as sensitive, MUST be sent only to the base URL's origin. Headers set on the request itself are sent where the request goes. A client without a base URL has no home origin, so its client-level headers go wherever each request is addressed; this MUST be documented.

**Responses**

- **FR-012**: A response MUST expose status code, status text, case-insensitive headers, final URL, elapsed time, the originating request (method, URL, headers) and the redirect history (empty when there were none). Elapsed time runs from the call, including any wait for a slot and all redirects, to the end of the body for a buffered response, or to the arrival of the headers for a streamed one.
- **FR-013**: A response MUST offer the body as bytes, as text and as decoded JSON, plus a `data` value chosen by the response type: JSON (default), text, bytes or stream. With the default type, `data` is decoded JSON when the response declares a JSON content type and text otherwise. A body that cannot be decoded as declared does not make the request fail: a decoding error is raised only when `data` or `json()` is read, and bytes and text stay available.
- **FR-014**: Buffered bodies MUST stay bounded by the feature 001 limit (64 MiB by default), changeable per client and per request.
- **FR-015**: Streaming MUST deliver the body in pieces (as bytes, text or lines) with backpressure and memory use independent of body size. The buffered body limit applies to a stream only if the developer sets one.
- **FR-016**: Leaving a streaming block, for any reason, MUST release or close the connection. A stream obtained by choosing the stream response type, without a block, MUST be closed by the caller; closing it or reading it to the end releases the connection and the request slot, and ends the total deadline.
- **FR-017**: Compression:
  - Both clients MUST ask for compressed responses (gzip, deflate, brotli, zstd) and decompress them transparently, for buffered and streamed bodies. A decompressed response no longer carries `Content-Encoding` or `Content-Length`.
  - The body limit applies to the decompressed size, so a small compressed body cannot expand past it. A stream has a limit only if the developer sets one, and its memory stays bounded either way. There is deliberately no compression-ratio limit (addendum A-16 mentions one), because the size limit already bounds memory.
  - A developer who sets their own `Accept-Encoding` header, at client or request level, receives the body as sent. A HEAD response keeps its headers as sent. A body with several encodings or an unsupported one is passed through undecoded, with its headers.
  - A corrupt or truncated compressed body is a decoding error, never a short body.
- **FR-018**: Empty bodies (204, 205, 304, HEAD, zero-length 200) MUST give these values for every response type, without raising:

  | Accessor | Value |
  |---|---|
  | bytes (`content`) | empty bytes |
  | `text` | empty string |
  | `json()` | `None` |
  | `data`, default or JSON type | `None` |
  | `data`, text type | empty string |
  | `data`, bytes type | empty bytes |
  | `data`, stream type | a stream that yields nothing |

**Status and errors**

- **FR-019**: A status rule MUST be settable per client and per request. By default there is none: every status is returned as a response, as in feature 001, and a status error is raised only when a rule rejects the status or the developer asks the response to raise. This is a deliberate difference from Dio. The rule applies to the final response only, never to redirect hops that are followed. It runs when the headers arrive, before the body is read; for a streamed request a rejected status is raised on entering the block.
- **FR-020**: Status errors MUST carry the response; whether the error body is downloaded MUST be configurable (default: yes, within the body limit). A response MUST also offer `raise_for_status()`, which raises that status error for any status outside 200–299, or, when the request has a status rule, for any status the rule rejects. There is one status error type; the code is read from it. When download is disabled and the rule rejects a status, the attached response has an empty body. The setting does not discard a body already read, so `raise_for_status()` on a buffered response keeps it; on an open stream it reads nothing, and the stream stays usable until closed. A downloaded error body of a streamed request is bounded by the default body limit.
- **FR-021**: All errors MUST share one base and distinguish at least: name resolution, connection, TLS, connect timeout, send timeout, receive timeout, total deadline, redirect, status, request construction, encoding and decoding, body too large, reading a consumed or closed stream, use of a closed client, and other transport failures. Each carries a category, the host and, where one exists, the request and response.
- **FR-022**: Error types published by feature 001 MUST keep matching the failures they matched before, with new types as refinements of them.
- **FR-023**: Error messages and representations MUST NOT include credentials, query values or header values. The request and response objects attached to an error do expose their headers and URL as data when read deliberately; their printed forms do not.

**Timeouts**

- **FR-024**: Timeouts MUST start and stop as follows:

  | Limit | Starts | Stops | Measures |
  |---|---|---|---|
  | Connect | request is ready to go (including waiting for a free request slot) | connection is ready, including name resolution and TLS | elapsed time |
  | Send | the connection starts taking the request body | the last of the body is handed to the connection, or a response head arrives | time without progress |
  | Receive | the request is handed to the connection | response body is complete | time without progress, before the first byte and between pieces |
  | Total deadline | the call is made | body is complete, or the streaming block is left | elapsed time, all redirects included |

  "Handed to the connection" is as far as Hyperly can see: data still in library and operating-system buffers (a few MB) is not observable, so a stall while sending a body that fits in those buffers is reported by the receive limit or the total deadline instead. A request without a body has no send phase. On a reused connection the connect limit covers only the wait for a slot. The connect, send and receive limits start fresh on each redirect hop; only the total deadline spans all hops. Time a streaming consumer spends not reading does not count toward the receive timeout.
- **FR-025**: The existing `timeout` setting keeps meaning the total deadline. By default, a buffered request has a 30 s total deadline and no separate connect, send or receive limits; a streaming request has no total deadline, with connect and receive limits of 30 s. A deadline or limit the developer sets applies to both kinds of request.

**Redirects**

- **FR-026**: Redirects (301, 302, 303, 307, 308) MUST be followed by default, up to 5, with both the switch and the maximum settable per client and per request. This replaces feature 001's never-follow behaviour.
- **FR-027**: Method and body MUST be handled as: 303 becomes GET (HEAD stays HEAD); 301 and 302 turn POST into GET and keep other methods; 307 and 308 keep method and body, including to a different origin. When the method becomes GET, body-describing headers are removed.
- **FR-028**: When a hop changes origin (scheme, host or port), `Authorization`, `Cookie`, `Proxy-Authorization` and any developer-named sensitive headers MUST be removed, and stay removed for later hops, unless the developer explicitly allows forwarding. That permission applies to redirects only and does not lift the base-URL scoping of FR-011. This covers headers only: a body kept by FR-027 is sent to the new origin even if it contains credentials, which MUST be documented with the advice to turn redirect following off for such requests.
- **FR-029**: An `https` to `http` redirect MUST NOT be followed unless explicitly allowed. The check applies only to redirects that would actually be followed.

**Connections and lifetime**

- **FR-030**: Connections MUST be reused by default. Each client MUST cap requests in progress across all hosts (default 100, whichever HTTP version is used); further requests wait for a free slot. A request holds its slot until its body is complete or, for a stream, until the stream is closed; redirect hops reuse the same slot. This cap, the maximum idle connections per host (default 16), idle expiry (default 30 s) and reuse on or off MUST be configurable per client. If every slot is held by open streams and both the connect limit and the deadline are turned off, further requests wait indefinitely; this MUST be documented. The number of requests waiting for a slot is not capped: each is a call the developer made. Requests that need the body as sent (HEAD, or their own `Accept-Encoding`) use a separate set of connections, so the idle maximum applies to each set.
- **FR-031**: Closing a client MUST refuse new requests and release its connections; both context-manager forms do this. Requests already in progress, including open streams, run to completion; requests still waiting for a slot fail at once with a client-closed error.

**Across the feature**

- **FR-032**: The asynchronous client MUST never block the event loop, and cancelling a waiting task MUST leave the client usable.
- **FR-033**: Clients MUST remain safe to share between threads and tasks, including on free-threaded Python.
- **FR-034**: Behaviour, defaults, failure modes and deliberate differences from Dio MUST be documented, and the parity matrix updated.

### Key Entities

- **Client configuration**: the defaults a client applies: base URL, headers, query parameters, timeouts, status rule, redirect settings, response type, limits.
- **Request**: method, final URL, headers, body and the effective settings after merging.
- **Response**: status, headers, body or stream, final URL, elapsed time, originating request, redirect history.
- **Redirect hop**: status, the URL requested and the destination given.
- **Error**: a category, safe message and host, with the request and response when they exist.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A developer can create, read, update and delete a resource on a JSON API with a base URL and a default header in 10 lines of code or fewer.
- **SC-002**: Synchronous and asynchronous clients give identical results for 100% of the acceptance scenarios.
- **SC-003**: Every row of the merge, serialization, empty-body, redirect and timeout tables has at least one passing test.
- **SC-004**: In 100% of cross-origin and downgrade redirect tests, the other origin receives no credential or sensitive header.
- **SC-005**: Streaming a 1 GiB response to a slow reader, compressed or not, adds less than 32 MiB of memory. A zstd body declaring a window over 8 MiB, which RFC 9659 forbids for HTTP, is excluded.
- **SC-006**: Each timeout fires no earlier than its limit and no more than 500 ms after it, measured one request at a time on the test platforms (the send limit with a body of at least 32 MiB).
- **SC-007**: 100 sequential GET requests to one origin reuse the connection (at most one spare may be opened); with a limit of 10 and 200 concurrent requests, no more than 10 are ever in progress at the server.
- **SC-008**: After 1,000 mixed requests, including failures and abandoned streams, closing the client leaves no extra connections, threads or tasks.

## Assumptions

- Built on feature 001's engine, API names and platform support; nothing there is redesigned. Existing calls keep working. Two intended behaviour changes: redirects are now followed by default (FR-026), so a 3xx is returned only when following is off; and compressed responses are now decompressed (FR-017), so the body and two headers differ from what was sent.
- Dio is the reference where this document is silent, unless the constitution requires a safer default.
- A request waiting for a free slot is bounded by the connect timeout and the total deadline.
- Environment proxy variables stay ignored and certificate verification stays on, as in feature 001.
- Product spec section 2.14 (request metadata "extra") is listed as context but belongs to feature 004, so it is excluded here.
- **Out of scope**: cancel tokens (003); interceptors and `extra` (004); transformers, custom encoders including custom query encoders, and server-sent events (005); multipart, uploads, downloads and progress (006); cookies, authentication helpers, proxy, TLS options, SSRF guard (007); retry, logging, client cloning (008); caching and HTTP/3 (009).
- Until feature 007, Hyperly is still not safe for untrusted URLs, and following redirects widens that exposure.
