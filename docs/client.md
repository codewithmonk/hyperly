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
| `data=` | form fields with `str` or number values | `application/x-www-form-urlencoded` |

A `Content-Type` header you set wins. Without a body, none is added. Two body arguments, a wrong type or a value that is not valid JSON (including NaN) raise before sending: `InvalidRequestError`, or its subclass `EncodingError` for encoding problems.

```python
import hyperly

with hyperly.Client(base_url="http://127.0.0.1:8000/api") as client:
    client.post("items", json={"name": "a"})
    client.request("PROPFIND", "items")
```
