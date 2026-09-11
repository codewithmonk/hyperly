# Data model: Cancellation

## CancelToken

| Attribute | Type | Rules |
|---|---|---|
| `is_cancelled` | bool | false until the first `cancel()`; never returns to false |
| `reason` | any object or `None` | `None` while live; after that the first `cancel()`'s argument, unchanged |

```text
live ──cancel(reason)──▶ cancelled        (no other transition; further cancel() does nothing)
```

Holds: the engine's cancellation token (source of truth) and the reason. Holds **no** reference to any request or response. Usable across clients, threads and event loops. Not a client setting.

## RequestCancelled (error)

Under `HyperlyError`, outside `TransportError` and `TimeoutError`.

| Field | Value |
|---|---|
| `category` | `"cancelled"` |
| `host` | the request's host |
| `message` | category and host only; never the reason |
| `reason` | the token's reason (class default `None`) |
| `request` | the request as built or sent |
| `response` | status, headers and URL if the final response's headers had arrived, with an empty body; else `None`. Intermediate (3xx) responses and the redirect history are never attached |

## One call with a token

| Phase | On cancel | Slot | Connection |
|---|---|---|---|
| before sending | fail, no network | never taken | none |
| waiting for a slot | leave the queue | never taken | none |
| name lookup | return at once | freed | none (the lookup thread finishes alone; it is counted once it has ended) |
| connect, TLS | abandon | freed | closed |
| sending | stop taking the body | freed | closed after buffered data; delayed if the server does not read (research 2) |
| awaiting headers, between hops | abandon, no further hop | freed | closed |
| buffered body | abandon | freed | closed |
| after the engine finished, before returning | discard the body | freed | pooled, as the exchange is complete |
| returned | nothing | as 002 | as 002 |

## Streamed response with a token

```text
open ──read──▶ consuming ──last piece──▶ consumed        (cancel after this: nothing)
  │                │
  └──cancel────────┴──▶ cancelled ──next read──▶ RequestCancelled
```

- Cancel while idle: the body is dropped and the slot freed at once, without a read.
- `close()` still wins over a later read: it raises `StreamError`, as in 002.

## Which outcome a call or read gets

First match wins:

| # | Condition | Outcome |
|---|---|---|
| 1 | the asyncio task was cancelled | `asyncio.CancelledError` |
| 2 | Ctrl-C handler raised (sync, main thread) | `KeyboardInterrupt` |
| 3 | a time limit had been seen to pass | that timeout error |
| 4 | the token was cancelled before the call returned, i.e. before its final cancellation check ran (also when the cancel lands in the 50 ms send/receive tick and no limit had been seen to pass) | `RequestCancelled` |
| 5 | anything else | the 002 result: response or error |

This table is the one place the order is defined; FR-014 and US7 refer to it.

## Memory on cancel

Response bytes received so far, stream buffers and the call's own state are released within 1 s. The request body held by a connection that is not closed (a stalled upload) is released when the connection is.
