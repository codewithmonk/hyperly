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

```python
import hyperly

with hyperly.Client(base_url="http://127.0.0.1:8000/api", headers={"Accept": "application/json"}) as client:
    client.post("items", json={"name": "a"})
    client.get("items", params={"tag": ["x", "y"], "page": 2}, headers={"X-Request-ID": "1"})
    client.request("PROPFIND", "items")
```
