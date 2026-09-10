# Data Model: Core Client Behaviours

All objects are immutable once built, except a response's body state. "Not given" is distinct from `None`: not given inherits, `None` turns off or removes.

## Client settings

| Field | Default | Rule | Per request? |
|---|---|---|---|
| `base_url` | none | absolute http(s), no query or fragment | no |
| `headers` | empty | merged by name ignoring case | yes |
| `params` | empty | merged by key | yes |
| `list_style` | `"repeat"` | `repeat`, `brackets`, `indices` | yes |
| `timeout` | 30 s buffered, off for streams | > 0, at most one year, or `None` | yes |
| `connect_timeout`, `receive_timeout` | off buffered, 30 s for streams | as above | yes |
| `send_timeout` | off | as above | yes |
| `follow_redirects` | `True` | bool | yes |
| `max_redirects` | 5 | integer ≥ 0 | yes |
| `allow_https_downgrade` | `False` | bool | yes |
| `allow_cross_origin_auth` | `False` | bool | yes |
| `sensitive_headers` | empty | header names, added to the fixed three | yes |
| `validate_status` | `None` | callable `int -> bool` | yes |
| `receive_error_body` | `True` | bool | yes |
| `response_type` | `"json"` | `json`, `text`, `bytes`, `stream` | yes |
| `max_body_size` | 64 MiB buffered, off for streams | 0 to 2**64-1, or `None` | yes |
| `max_requests` | 100 | integer ≥ 1 | no |
| `max_idle_per_host` | 16 | integer ≥ 0, applied to each of the two internal pools | no |
| `idle_timeout` | 30 s | > 0 or `None` | no |
| `reuse_connections` | `True` | bool | no |

## Merge order for query keys
client `params` < query already in the URL < request `params`. A request `None` removes the key from both lower levels.

## Request
`method`, `url` (final, without user info), `headers`, `content` (`bytes` or `None`). Its `repr` shows method, scheme, host and path only.

At most one of `content`, `text`, `json`, `data`.

## Response
`status_code`, `reason_phrase`, `headers`, `url`, `elapsed` (to the end of the body when buffered, to the head when streamed), `request`, `history`, `encoding`, and the body as `content`, `text`, `json()`, `data`.

Body states:

```text
buffered:  read ─▶ closed (content kept, slot released)
streamed:  open ─▶ consuming ─▶ consumed ─▶ closed
              └──────────── close / error ──▶ closed
```
Reading a consumed or closed stream raises `StreamError`. `content` on an unread stream raises `StreamError`.

## Redirect (one hop)
`status_code`, `url` (requested), `location` (resolved destination). `history` is oldest first.

## Error
`category`, `host`, `message`, `request` (or `None`), `response` (status errors; or `None`), `history` (redirect errors). Messages hold category, host and a fixed detail only.
