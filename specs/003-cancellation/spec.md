# Feature Specification: Cancellation

**Feature Branch**: `003-cancellation`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "Feature 003: Cancellation. Give Hyperly a cancel token (Dio's CancelToken equivalent) that can abort requests at any point in their lifecycle, with no leaked sockets, tasks or pool connections. Reuse the request and response types, error hierarchy and timeout model of features 001 and 002; do not redesign them. Context: product spec section 2.4; addenda A-9, A-10, A-23."

Every behaviour in this document applies to both the synchronous and the asynchronous client unless it says otherwise.

**Starting point** (feature 002, kept as it is): cancelling an asyncio task already stops its request and frees the request slot while it waits for a slot, connects, secures the connection, sends, waits for headers or reads the body. There is no cancel token, no cancellation error, and no way to stop a synchronous call from outside.

## Clarifications

### Session 2026-12-11

- Q: What does cancelling the asyncio task raise? → A: The standard `asyncio.CancelledError`, as today; only token cancellation raises Hyperly's error.
- Q: `cancel()` is called as the response completes. What happens? → A: A call that has not yet returned raises cancellation.
- Q: Can code be notified when a token is cancelled? → A: Yes, by awaiting or waiting on it; no callbacks.
- Q: Should Ctrl-C abort a blocked synchronous call? → A: Yes, in this feature.
- Q: A call has both its token and its asyncio task cancelled before it returns. Which exception? → A: Always `asyncio.CancelledError`, whichever happened first.
- Q: What is the error raised by a token cancel called? → A: `RequestCancelled`.
- Q: A late cancel discards a completed response. What of it can the caller read from the error? → A: Status and headers whenever they had arrived, never the body.
- Q: Can a cancelled token be used for new requests? → A: No. Every later request with it fails at once; use a new token.
- Q: How is a name lookup that cannot be stopped treated? → A (architect review, approved by the owner 2026-12-12): the call and slot return at once; the lookup ends by itself and its thread is counted once it has ended (FR-006, SC-003).
- Q: Where is the stalled-upload exception stated? → A: As a defined term, "Stalled upload", referred to wherever the connection is said to close (before FR-006).
- Q: Is there a bound on data that still arrives after cancel? → A: No bound is promised; only that Hyperly reads no more of the request body after `cancel()` returns (edge cases).
- Q: How is "never block the event loop" measured? → A: Against feature 002's event-loop gap limit, under a burst of cancels (FR-018, SC-007).
- Q: What is the Ctrl-C limit on Windows? → A: 250 ms until measured; 100 ms on Linux and macOS (FR-021).
- Q: Is memory released on cancel? → A: Yes within 1 s, including the upload body (released when the request ends); only the connection of a stalled upload stays (FR-015a, SC-008).
- Q: How is the stalled upload handled now that macOS and Windows measured unbounded (not released within 600 s, 9 of 9 runs each)? → A (architect review, approved by the owner 2026-12-12): exception re-approved per platform with an owner waiver in plan.md; the body is released early in 003; the socket fix is a separate follow-up feature.
- Q: What does the error carry when cancelled between redirect hops? → A: No response, and no intermediate responses (FR-011).
- Q: The request is fully sent and only the answer is awaited. Does `cancel()` still cut it off? → A: Yes, forcibly, in every phase and for every method.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Create and use a cancel token (Priority: P1)

A developer creates a token, passes it to a request, cancels it with a reason, and can ask the token whether it was cancelled and why.

**Why this priority**: Every other story builds on the token.

**Independent Test**: Cancel a token before making a request and check the error, the token's state, and that the server saw nothing.

**Acceptance Scenarios**:

1. **Given** a new token, **When** inspected, **Then** it reports not cancelled and has no reason.
2. **Given** a token, **When** `cancel("why")` is called, **Then** it reports cancelled and returns that reason.
3. **Given** an already cancelled token, **When** a request is made with it, **Then** the cancellation error (`RequestCancelled`) is raised carrying the reason, and no name lookup, connection or data leaves the machine.
4. **Given** a token that is never cancelled, **When** requests use it, **Then** they behave exactly as without a token.
5. **Given** code waiting on a token, **When** it is cancelled from any thread or task, **Then** the wait ends; a token already cancelled does not wait at all.

---

### User Story 2 - Cancel an asynchronous request in flight (Priority: P1)

A developer cancels a token, or the task that is awaiting the request, and the network operation is abandoned wherever it has got to.

**Why this priority**: The main reason to cancel: stop paying for work nobody wants.

**Independent Test**: Stall a request in each phase against local fixtures, cancel, and check the error, the time taken, that the server sees the connection close, and that the client still works.

**Acceptance Scenarios**:

1. **Given** a request waiting for a slot, resolving a name, connecting, securing the connection, sending or awaiting headers, **When** its token is cancelled, **Then** the call raises the cancellation error with the reason within 100 ms.
2. **Given** such a request had a connection of its own, **When** it is cancelled, **Then** that connection is closed (a stalled upload excepted) and the request slot is free.
3. **Given** a request following redirects, **When** cancelled during any hop, **Then** no further hop is started.
4. **Given** a task awaiting a request, **When** the task is cancelled, **Then** the request is abandoned in the same way, and the caller receives the standard `asyncio.CancelledError`, as today, not Hyperly's cancellation error.

---

### User Story 3 - Cancel a synchronous request from another thread (Priority: P1)

A developer using the synchronous client cancels a token from another thread, and the blocked call returns promptly.

**Why this priority**: Without this a synchronous caller can only wait for a timeout.

**Independent Test**: Block a synchronous call on a silent server, cancel from a second thread, and time the return.

**Acceptance Scenarios**:

1. **Given** a synchronous call blocked in any of the phases of story 2, **When** another thread cancels its token, **Then** the call raises the cancellation error with the reason within 100 ms.
2. **Given** a blocked synchronous call, **When** it waits, **Then** other Python threads keep running, including the one that will cancel.
3. **Given** a blocked synchronous call, **When** the user presses Ctrl-C, **Then** the request is abandoned within 100 ms (250 ms on Windows), as in story 2, and `KeyboardInterrupt` is raised; the token, if any, is not cancelled.

---

### User Story 4 - Tell cancellation from timeouts and failures (Priority: P1)

A developer handles "we stopped it" separately from "it took too long" and "it failed".

**Why this priority**: Retry logic and logging must not treat a deliberate cancel as a fault.

**Independent Test**: Provoke a cancel, each of the four time limits and a connection failure, and compare error types.

**Acceptance Scenarios**:

1. **Given** a cancelled request, **When** the error is caught, **Then** it is the cancellation error: not a timeout, not a transport failure, and it carries the token's reason, the request and, if headers had arrived, the response without its body.
2. **Given** a request with a token that is not cancelled, **When** a time limit passes or the connection fails, **Then** the same error as in feature 002 is raised.
3. **Given** code that catches transport or timeout errors, **When** a request is cancelled, **Then** that code does not catch it.

---

### User Story 5 - Share one token across many requests (Priority: P2)

A developer governs a group of requests, for example everything behind one screen or one job, with a single token.

**Why this priority**: The common Dio use; useful but built on stories 1 to 3.

**Independent Test**: Start many requests on one token, cancel once, and check that all of them end.

**Acceptance Scenarios**:

1. **Given** 100 requests in progress or waiting on one token, from both clients and several threads, **When** it is cancelled once, **Then** all raise the cancellation error.
2. **Given** a cancelled token, **When** cancelled again, **Then** nothing happens and the first reason is kept.
3. **Given** a request that has completed, **When** its token is cancelled, **Then** its response and body are unchanged.
4. **Given** requests with different tokens, **When** one token is cancelled, **Then** the others are unaffected.

---

### User Story 6 - Cancel while the body is being read (Priority: P2)

A developer cancels during a large download or a stream and the server stops being read.

**Why this priority**: Streams can be long or endless; leaving them running wastes server work.

**Independent Test**: Stream from a server that keeps sending, cancel mid-way, and check the server sees the connection close and the next request uses a clean one.

**Acceptance Scenarios**:

1. **Given** a buffered request whose body is arriving, **When** cancelled, **Then** the call raises the cancellation error and no partial body is returned as complete.
2. **Given** a stream blocked on its next piece, **When** cancelled, **Then** the read raises the cancellation error within 100 ms, without waiting for more data.
3. **Given** a stream the developer is not currently reading, **When** its token is cancelled, **Then** the connection is closed and the slot freed at once, and the next read raises the cancellation error.
4. **Given** a body that was only partly received when it was cancelled, **When** the next request is made, **Then** it does not reuse that connection.
5. **Given** several HTTP/2 requests sharing a connection, **When** one is cancelled, **Then** only that one stops and the others complete.

---

### User Story 7 - Predictable outcome when events collide (Priority: P2)

A developer gets exactly one result when cancel, completion and a timeout happen at nearly the same moment.

**Why this priority**: Races are rare but produce hangs and impossible states if undefined.

**Independent Test**: Repeat cancels timed against completion and against each limit many thousands of times and check every call ends once with an allowed outcome.

**Acceptance Scenarios**:

1. **Given** a cancel and a completion at the same moment, **When** the call ends, **Then** the outcome follows this rule: a call or read that has not returned when `cancel()` returns raises cancellation, even if the response had already arrived complete.
2. **Given** a cancel and a time limit at the same moment, **When** the call ends, **Then** exactly one of the two errors is raised, by the order in FR-014: cancellation if `cancel()` had returned before the call did and the limit had not yet passed, otherwise the timeout.
3. **Given** any such collision, **When** repeated, **Then** there is no crash, hang or second delivery of a result, and the slot is freed once.

---

### User Story 8 - Leave nothing behind (Priority: P3)

A developer can cancel thousands of requests in a long-running process without it accumulating anything.

**Why this priority**: Proof of the guarantees above under load.

**Independent Test**: Run a stress test cancelling in random phases, then count connections, open files, threads, tasks and free slots.

**Acceptance Scenarios**:

1. **Given** 5,000 requests cancelled at random moments in both clients, **When** the clients are closed, **Then** connections, open files, threads and tasks are back to their starting counts.
2. **Given** the same on free-threaded Python with tokens cancelled from many threads, **When** run, **Then** the results are the same.
3. **Given** a long-lived token used by many completed requests, **When** memory is measured, **Then** it does not grow with the number of requests.

### Edge Cases

- A token cancelled while the request's status rule or other developer code is running: the cancellation takes effect when that code returns; Hyperly cannot interrupt it.
- A status rule rejects a response and the token is cancelled while the error body downloads: the cancellation error is raised.
- Cancel after headers arrive for a stream but before the first read: the first read raises it.
- A stream cancelled after its last piece was delivered: no error, it simply ends.
- Cancel after part or all of a request was sent: the call still ends at once, and the server may have acted, or may yet act, on it. Cancelling does not undo anything and the outcome may be unknowable. After `cancel()` returns, Hyperly reads no more of the request body. Data already handed to the network stack, which can be several megabytes, may still reach the server, and a small body may arrive complete. No size limit is promised. This is documented, with the advice not to cancel a write whose result you need.
- Cancel after the client was closed: allowed and harmless; in-progress requests that feature 002 lets finish can still be cancelled.
- `cancel()` called from inside a request's own status rule or while iterating its own stream: no deadlock.
- A token that was never used, or is discarded while requests still run: those requests are unaffected.
- Something other than a token passed as the token: a request-construction error before sending.
- Waiting on a token that is never cancelled: the wait lasts until its own time limit or, for an awaited wait, until the task is cancelled.
- Ctrl-C reaches Python's main thread only: a blocked call on another thread is not interrupted by it.
- Ctrl-C while the program has its own handler for it: the handler runs; the request is abandoned only if the handler raises.

## Requirements *(mandatory)*

### Functional Requirements

**The token**

- **FR-001**: Hyperly MUST offer a cancel token that can be passed to any request call, including streaming ones, on either client. It is set per request, not as a client default.
- **FR-002**: A token MUST offer `cancel` with an optional reason, whether it is cancelled, and the reason. The reason is whatever value the developer passed, returned unchanged.
- **FR-003**: Cancelling MUST be permanent: there is no reset, and every later request given a cancelled token fails as in FR-005 with the original reason. It MUST also be safe to repeat (the first reason wins), safe from any thread or task, never block the caller and never raise.
- **FR-004**: A token MUST be usable by many requests at once, across clients, threads and event loops, and MUST NOT keep finished requests or responses in memory.

**What cancelling does**

- **Stalled upload** (defined term): a request body being sent to a server that has stopped reading it. On cancel the call returns and the slot is freed at once, but the connection stays open until the operating system gives up on it (about 30 s on Linux; measured as not released within 600 s on macOS and Windows, so there it is documented as unbounded). The request body is released as soon as the request ends, even while the connection stays open. Wherever this document says a connection is closed on cancel, it means "a stalled upload excepted". The same holds after `SendTimeout` and `DeadlineExceeded` from feature 002.
- **FR-005**: A request whose token is already cancelled MUST fail before any network activity.
- **FR-006**: Cancelling MUST abandon the network operation, not only the waiting, in every phase: waiting for a slot, name lookup, connecting, securing the connection, sending, awaiting headers, between redirect hops, receiving a buffered body and streaming. It is forcible in all of them and for every method: Hyperly MUST NOT wait for the server's answer, even when the whole request has been sent. A name lookup that has already started cannot be stopped: cancelling returns the call and frees the slot at once, and the lookup ends by itself, holds no connection and has its result discarded.
- **FR-007**: A connection used by a cancelled request MUST NOT be reused if its exchange was not complete. On a shared (multiplexed) connection only the cancelled request is stopped. A connection that is not reused is closed at once (a stalled upload excepted: on Linux within about 30 s, on macOS and Windows not bounded; the documentation says so).
- **FR-008**: The request slot MUST be released as soon as the request is cancelled, whether or not the developer closes the response.
- **FR-009**: Cancelling the asyncio task that awaits a request MUST keep abandoning the request, as in feature 002, and MUST NOT cancel the token or any other request sharing it. If a call's task and token are both cancelled before it returns, the caller MUST receive `asyncio.CancelledError`, whichever happened first, never wrapped or replaced; the token still reports it was cancelled and why.
- **FR-010**: Cancelling a token after a request has completed MUST have no effect on it.

**Errors**

- **FR-011**: A new cancellation error, `RequestCancelled`, MUST sit under the common error base, outside the transport and timeout branches, with category, host, request, response when there is one, and the reason. The response is present only when the final response's status and headers had arrived, even if the body was complete; it carries no body, and reading its body gives empty bytes. Cancelling between redirect hops, or while a redirect response is being followed, gives no response: intermediate responses are never attached.
- **FR-012**: Its message and printed form MUST NOT include the reason, credentials, query values or header values; the reason is read as data.
- **FR-013**: A time limit MUST never be reported as cancellation, nor cancellation as a time limit or transport failure. Timeouts keep the meanings of feature 002.
- **FR-014**: Each call or read MUST end exactly once, with one outcome, whatever collides. A call or read that has not returned when `cancel()` returns MUST raise cancellation, unless a time limit had already passed or its task was cancelled (FR-009). A call or read has returned once its final cancellation check has run; the guarantee covers every `cancel()` that returns before that check. The full order of outcomes is given once, in data-model.md ("Which outcome a call or read gets").
- **FR-021**: Ctrl-C during a blocked synchronous call or read MUST abandon the request as cancellation does and raise `KeyboardInterrupt`, without cancelling the token, within 100 ms on Linux and macOS and within 250 ms on Windows (to be confirmed by tests on every platform). This applies where Python delivers the signal, the main thread.

**Never stuck**

- **FR-015**: Cancellation MUST NOT leave any request, lock, queue or slot permanently held, whatever phase it hits and however many requests share the token. (Dio's QueuedInterceptor stalled when a request was cancelled mid-callback.)
- **FR-015a**: On cancel, memory held for the request (the response received so far, stream buffers, the call's own state) MUST be released within 1 s, including the request body, which is released when the request ends even for a stalled upload (the connection and its socket buffers are not, see "Stalled upload").
- **FR-016**: Hyperly's own waiting MUST always be interruptible by cancellation, even when every time limit is turned off.

**For later features**

- **FR-017**: A step that runs between parts of a request MUST be able to ask whether the token is cancelled and stop with `RequestCancelled`, so that interceptors (004) can check between each other. Beyond that, the token MUST let developers be notified of cancellation by waiting for it, awaited in asynchronous code and blocking (with an optional time limit) in synchronous code. It MUST NOT accept callbacks.

**Across the feature**

- **FR-018**: Cancellation MUST add no event-loop work beyond the per-completion cost of feature 002's bridge (the limits are in SC-007), and clients MUST stay usable after any cancellation.
- **FR-019**: Existing calls without a token MUST behave as in feature 002.
- **FR-020**: Behaviour, thread safety, what cancellation cannot undo, how task cancellation and token cancellation differ and differences from Dio MUST be documented, and the parity matrix updated.

### Key Entities

- **Cancel token**: cancelled or not, and the reason; shared by any number of requests.
- **Cancellation error** (`RequestCancelled`): category, safe message and host, with the request, the response (status and headers, no body) when headers had arrived, and the reason.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In every phase listed in FR-006, a cancelled call ends within 100 ms of `cancel()`, measured one request at a time on an otherwise idle runner; a relaxed limit on macOS Intel in CI is allowed once measured, as feature 002 does for the heartbeat.
- **SC-002**: In 100% of in-flight cancellations on a connection of its own, the server sees that connection close within 1 s, except a stalled upload (defined before FR-006: released when the operating system gives up, about 30 s on Linux; on macOS and Windows not released within 600 s in the measurements, so no bound is promised there, and the documentation says so with an operator note). For an upload to a server that is still reading, the 1 s starts when the server has read the data already sent.
- **SC-003**: After 5,000 cancelled requests and closing the clients (on Linux, for stalled uploads, after the release time in SC-002; on macOS and Windows, stalled uploads are excluded from the counts), connections, open files, threads and tasks are back to their starting counts. Threads of a name lookup still running at cancel time are counted once that lookup has ended.
- **SC-004**: 10,000 timed collisions of cancel, completion and timeout give no crash, no hang and no call ending twice.
- **SC-005**: Making 10,000 requests with one never-cancelled token adds no more than 1 MiB over the same without a token.
- **SC-006**: Every acceptance scenario holds for both clients where it applies, on standard and free-threaded Python.

- **SC-007**: (a) While 1,000 requests on one token are cancelled at once, the asynchronous client's event loop is blocked for no longer than the limit used for feature 002 (50 ms), or, on a machine where feature 002's own burst of 1,000 failed connections already exceeds that, no longer than 1.25 times the longest block that burst causes, plus 10 ms. (b) While 100 requests on one token are cancelled at once, and during each batch of 100 in the random-phase cancels, the loop is never blocked for longer than the limit used for feature 002 (50 ms; 100 ms on macOS Intel in CI). Amended 2026-12-13 on the architect's proposal, approved by the owner: a flat 50 ms for 1,000 cancels cannot be met while 002's bridge takes the GIL once per completed future (cancels measured 26 to 175 ms, 002's burst 73 to 94 ms). The first CI run on Linux measured 34 ms for 1,000 cancels against 17 ms for 1,000 failures, so the flat limit holds there and the relative bound only matters on slower machines. A follow-up feature may batch completions in the bridge and then restore a flat limit. The test compares the best of five cancel runs with the median of five failure runs, alternated, since single runs vary by a factor of two on one machine.
- **SC-008**: Over 25 rounds of 1,000 cancelled 8 MiB downloads in random phases (after 20 warm-up rounds), process memory does not grow by more than 3 MiB per round, measured as the mean change between consecutive rounds with the single largest jump left out. (Amended 2026-12-13, owner-approved, and refined after the second CI run. A fixed bound could not be met reliably: with 50 downloads open at once, the allocator keeps 100 to 300 MiB, reaches it in steps of up to 160 MiB and takes about 15 rounds to settle, so fixed 8 MiB and 64 MiB bounds failed on some runners, and a median slope across rounds failed on a macOS run whose single step fell mid-run. Memory the allocator keeps stops growing; a leak does not. The check reliably flags a leak of about 16 KiB per cancelled download or more, and a retained 8 MiB body by a wide margin.)

## Assumptions

- Builds on feature 002 as it stands on its branch. Feature 002 is **not yet merged** to `main` and its full CI run is still outstanding.
- The names follow the product spec's example: a `CancelToken` passed as `cancel_token=`.
- Closing a client keeps feature 002's behaviour (running requests finish). A token is how to stop them.
- Name lookup cannot be stalled by the current test fixtures: it is tested by a unit test with a resolver that never answers, and the end-to-end stress test uses addresses that need no lookup.
- A connection that Hyperly opens in the background and does not use for the cancelled request may be kept for later requests (the spare-connection behaviour documented in 002).
- **Out of scope**: the interceptor chain and queued interceptors, including the per-callback timeout of addendum A-10 (004); transformers and SSE/NDJSON (005); multipart and transfer progress (006); cookies, auth, proxy, TLS options, SSRF guard (007); retry, logging, cloning (008); caching and HTTP/3 (009). Child tokens and cancel-after-a-delay helpers are not included; time limits already cover the latter.
