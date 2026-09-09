# Hyperly — Expanded Product & Feature Specification

## 1. Product objective

Hyperly is a high-performance, Rust-powered HTTP client for Python.

**Core product requirement: Hyperly should aim for functional feature parity with Flutter Dio, adapted to Python and server-side development.**

Dio is the functional reference, not a source-code or API compatibility target.

Hyperly should provide:
- The familiar developer experience of a high-level HTTP client.
- The configurability and extensibility of Dio.
- Efficient networking and resource management through Rust.
- Native integration with Python and asyncio.
- A production-quality implementation suitable for backend applications.

Reference implementation: https://pub.dev/packages/dio

Official documentation: https://pub.dev/documentation/dio/latest/

---

## 2. Feature parity requirements

### 2.1 HTTP request methods

Support all standard request methods:

- GET
- POST
- PUT
- PATCH
- DELETE
- HEAD
- OPTIONS
- Arbitrary/custom HTTP methods through a generic request method.

Provide convenience methods and a generic request API.

```python
client.get("/users")
client.post("/users", json={"name": "Akash"})
client.put("/users/1", json={"name": "Updated"})
client.patch("/users/1", json={"active": True})
client.delete("/users/1")
client.head("/users")
client.options("/users")

client.request("PROPFIND", "/resource")
```

Support absolute URLs and base-URL-relative requests.

### 2.2 Global configuration and request options

Dio provides global `BaseOptions` and per-request `Options`, which are merged into the effective request configuration.

Hyperly should implement equivalent functionality.

Client-level configuration:

```python
client = hyperly.Client(
    base_url="https://api.example.com",
    headers={"Accept": "application/json"},
    timeout=30,
    connect_timeout=5,
    receive_timeout=20,
    max_connections=100,
    follow_redirects=True,
    max_redirects=5,
)
```

Per-request configuration should override applicable client defaults:

```python
response = client.get(
    "/users",
    headers={"X-Request-ID": "123"},
    timeout=10,
)
```

Configuration should cover:

- Base URL.
- Default HTTP method where appropriate.
- Default headers.
- Default query parameters.
- Default content type.
- Response type.
- Connection timeout.
- Send timeout.
- Receive timeout.
- Redirect behavior.
- Maximum redirect count.
- Persistent connections.
- Connection pool limits.
- Proxy configuration.
- TLS configuration.
- Certificate verification.
- Response status validation.
- Error-response body handling.
- Request and response metadata.
- Query parameter serialization.
- Default authentication.
- Default cookies.

Implement a predictable configuration precedence model:

**Request-level configuration → client-level configuration → library defaults.**

The exact merge rules must be documented, particularly for headers, query parameters, authentication, and timeout values.

### 2.3 Interceptors and middleware

This is a major Dio feature and must be part of Hyperly.

Interceptors should be able to observe or modify the request lifecycle.

Support three primary interception stages:

1. Request interception.
2. Response interception.
3. Error interception.

Example:

```python
class AuthInterceptor:
    async def on_request(self, request):
        request.headers["Authorization"] = "Bearer token"
        return request

    async def on_response(self, response):
        return response

    async def on_error(self, error):
        raise error


client.add_interceptor(AuthInterceptor())
```

The API should support:

- Multiple interceptors.
- Defined interceptor execution order.
- Request mutation.
- Response mutation.
- Error inspection and transformation.
- Short-circuiting a request with a synthetic response.
- Rejecting a request before network execution.
- Recovering from an error where appropriate.
- Removing individual interceptors.
- Clearing interceptors.
- Global and client-specific interceptors.

Interceptors must work with both synchronous and asynchronous clients.

#### Queued interceptors

Dio provides queued interceptors for situations where interceptor operations must execute sequentially.

Hyperly should support an equivalent mechanism.

Use cases:
- Refreshing expired access tokens.
- Coordinating authentication.
- Fetching a CSRF token before sending requests.
- Serializing access to shared mutable state.

Normal interceptors should support concurrent requests. Queued behavior should be explicitly opted into.

#### Interceptor execution semantics

Define and document:
- Ordering.
- Whether execution is sequential or concurrent.
- Error propagation.
- Cancellation propagation.
- Short-circuit behavior.
- Re-entry behavior during retries.
- Whether an interceptor runs again for redirected or retried requests.

Avoid hidden or surprising execution behavior.

### 2.4 Request cancellation

Implement first-class cancellation.

Dio uses a `CancelToken`, which can be shared across multiple requests.

Hyperly should offer an equivalent Python API:

```python
token = hyperly.CancelToken()

response = await client.get(
    "/users",
    cancel_token=token,
)

token.cancel("User cancelled the operation")
```

Requirements:

- Cancel an individual request.
- Share one token across multiple requests.
- Cancel all requests associated with a token.
- Support cancellation before network execution.
- Support cancellation during connection establishment.
- Support cancellation while sending a request.
- Support cancellation while receiving a response.
- Propagate cancellation through the Rust engine.
- Release resources and connections correctly.
- Distinguish cancellation errors from network failures.

Cancellation must be genuine: it must stop or abort the underlying operation where possible, not merely stop waiting for its result.

Provide a Python-friendly cancellation exception.

### 2.5 Request and response transformation

Dio has a Transformer abstraction that can modify data before sending and after receiving it.

Hyperly should provide equivalent extensibility.

Request transformations:
- JSON encoding.
- Form URL encoding.
- Multipart encoding.
- Custom serialization.
- Custom content-type handling.
- Custom request encoders.

Response transformations:
- JSON decoding.
- Text decoding.
- Raw bytes.
- Streaming response bodies.
- Custom response decoders.
- Content-type-aware decoding.
- Custom deserialization.

Proposed response types:

```python
hyperly.ResponseType.JSON
hyperly.ResponseType.TEXT
hyperly.ResponseType.BYTES
hyperly.ResponseType.STREAM
```

Example:

```python
response = client.get(
    "/users",
    response_type=hyperly.ResponseType.JSON,
)
```

Allow custom transformers without coupling the public API to Rust implementation details.

Performance requirements:
- Efficient UTF-8 decoding.
- Efficient JSON processing.
- Avoid unnecessary byte-to-string-to-byte conversions.
- Avoid unnecessary copies between Python and Rust.
- Consider optional background JSON decoding for large responses.
- Benchmark decoding strategies before selecting defaults.

### 2.6 FormData and multipart requests

Implement a proper multipart/form-data API.

Support:
- Text form fields.
- Binary fields.
- File uploads.
- Multiple files.
- File-like Python objects.
- In-memory byte streams.
- Streaming file uploads.
- Explicit filenames.
- Per-part content types.
- Multipart boundaries.
- Correct content-length handling when known.

Example:

```python
form = hyperly.FormData({
    "name": "Akash",
    "document": hyperly.MultipartFile.from_path(
        "report.pdf"
    ),
})

response = client.post(
    "/upload",
    data=form,
)
```

Multipart encoding must be standards-compliant and should support large uploads without requiring the entire file to be loaded into memory.

### 2.7 File downloads and uploads

Provide dedicated convenience APIs.

Download:

```python
client.download(
    url="/files/report.pdf",
    destination="report.pdf",
    on_progress=download_progress,
)
```

Upload:

```python
client.upload(
    url="/files",
    file="report.pdf",
    on_progress=upload_progress,
)
```

Progress callback:

```python
def download_progress(received: int, total: int | None):
    print(received, total)
```

Requirements:
- Upload progress.
- Download progress.
- Unknown total-size support.
- Streaming transfers.
- Large-file support.
- File-like objects.
- Cancellation.
- Timeout enforcement.
- Correct cleanup after failures.
- Avoid buffering entire files unnecessarily.

Progress reporting should not significantly degrade throughput.

### 2.8 Timeout configuration

Implement independent timeout controls:

- Connection timeout.
- Send timeout.
- Receive timeout.
- Optional overall request deadline.

Support client defaults and per-request overrides.

Timeout errors must be distinguishable from cancellation, DNS failures, TLS failures, and other network errors.

Define precisely when each timeout begins and ends.

### 2.9 Redirect handling

Support:
- Automatic redirects.
- Disabling redirects.
- Maximum redirect count.
- Redirect history.
- Redirect status codes.
- Redirect destination inspection.
- Correct method handling across redirects.
- Correct handling of request bodies during redirects.
- Security controls around cross-origin redirects and sensitive headers.

Expose redirect history through the response.

Do not silently forward credentials to unrelated origins.

### 2.10 Response handling

The response object should expose:

```python
response.data
response.status_code
response.status_message
response.headers
response.cookies
response.request
response.url
response.redirects
response.extra
response.elapsed
response.content
response.text
response.json()
response.raise_for_status()
```

Requirements:
- Raw bytes.
- Text.
- Decoded JSON.
- Streaming bodies.
- Response headers.
- Status information.
- Original request information.
- Effective response URL.
- Redirect history.
- Response metadata.
- Correct handling of non-success status codes.
- Optional access to error response bodies.

Response header access should be case-insensitive.

Response streaming must support backpressure and must not buffer an unbounded response into memory.

### 2.11 Status validation and error responses

Provide configurable success-status validation.

For example:

```python
client.get(
    "/resource",
    validate_status=lambda status: status < 500,
)
```

Support configuration equivalent to Dio's `validateStatus` and `receiveDataWhenStatusError`.

The library must distinguish:
- Connection errors.
- DNS errors.
- TLS errors.
- Connection timeouts.
- Send timeouts.
- Receive timeouts.
- Cancellation.
- Redirect errors.
- Response status errors.
- Request construction errors.
- Serialization and deserialization errors.

Create a structured exception hierarchy with useful context.

A failed HTTP status should not be confused with a failure to establish an HTTP connection.

### 2.12 Query parameter serialization

Support complex query parameter serialization.

Examples:

```python
client.get(
    "/search",
    params={
        "q": "python",
        "tags": ["rust", "networking"],
        "page": 2,
    },
)
```

Provide configurable list serialization strategies:

- Repeated keys: `tag=a&tag=b`.
- Bracket notation: `tag[]=a&tag[]=b`.
- Indexed notation: `tag[0]=a&tag[1]=b`.
- Other supported serialization strategies where justified.

Support custom query encoders and correct URL encoding.

Document how `None`, booleans, nested dictionaries, and collections are serialized.

### 2.13 Header management

Support:
- Client-level headers.
- Request-level headers.
- Case-insensitive header lookup.
- Header replacement and merging.
- Default content-type behavior.
- Custom headers.
- Multiple header values where valid.
- Correct protocol-specific header handling.

HTTP/2 requires lowercase header names on the wire. The public API should not promise preservation of original header casing when the protocol does not support it.

### 2.14 Request metadata and extra fields

Provide a metadata field that can travel through the request lifecycle without being transmitted as an HTTP header.

Example:

```python
response = client.get(
    "/users",
    extra={
        "trace_id": "abc123",
        "feature": "user-profile",
    },
)
```

Metadata should be accessible from relevant request, response, and interceptor objects.

It must remain separate from actual wire-level HTTP headers.

### 2.15 Authentication

Provide built-in support for common authentication patterns:

- Basic authentication.
- Bearer tokens.
- Custom authentication mechanisms.
- Authentication through interceptors.

Do not make token refresh behavior implicit. Provide the extension points needed for safe refresh implementations.

### 2.16 Cookies

Support cookie storage and sending.

Requirements:
- Cookie parsing.
- Cookie persistence.
- Domain and path rules.
- Expiration.
- Secure cookies.
- HttpOnly cookies.
- SameSite handling where relevant.
- Client-level cookie storage.
- Custom cookie storage backends.
- Cookie isolation between clients.

Provide a cookie jar abstraction.

Dio offers cookie management through its ecosystem; Hyperly should provide a first-class cookie capability rather than requiring every user to implement it manually.

### 2.17 Proxy support

Support:
- HTTP proxies.
- HTTPS proxy tunneling.
- SOCKS proxies where supported.
- Proxy authentication.
- Per-client proxy configuration.
- Per-request overrides where appropriate.
- Environment-variable proxy configuration as an optional behavior.
- Proxy bypass rules.

Proxy behavior must be documented for DNS resolution, TLS, and connection pooling.

### 2.18 TLS and certificate configuration

Support:
- Standard certificate verification.
- Custom certificate authorities.
- Client certificates / mutual TLS.
- Custom TLS configuration.
- Certificate pinning as an explicit advanced capability.
- Secure defaults.

Never disable certificate verification by default.

Certificate pinning should have a carefully documented rotation and failure strategy.

### 2.19 HTTP adapter and transport extensibility

Dio separates its high-level API from its actual HTTP adapter.

Hyperly should preserve this architectural principle.

Define a transport abstraction that separates:
- Public Python API.
- Request lifecycle and middleware.
- HTTP engine.
- Network transport.

Potential use cases:
- Alternative HTTP engine implementations.
- Test transports.
- Mock transports.
- Custom connection behavior.
- Specialized transport integrations.

A custom adapter should not require users to understand internal Rust implementation details.

Do not expose unstable internal Rust types as part of the public Python API.

### 2.20 Logging and debugging

Provide an optional logging interceptor.

Requirements:
- Request method and URL.
- Request headers.
- Request body, optionally.
- Response status.
- Response headers.
- Response body, optionally.
- Errors.
- Timing information.
- Redaction of sensitive headers and fields.
- Configurable verbosity.
- Integration with Python's standard `logging` module.

Logging must be disabled or conservative by default.

Never log credentials, tokens, cookies, or sensitive request bodies without explicit configuration.

### 2.21 Cloning and client configuration reuse

Provide a way to clone a client or derive another client with modified configuration.

Example:

```python
admin_client = client.clone(
    headers={"X-Client-Type": "admin"},
)
```

Define whether cloning shares or creates:
- Connection pools.
- Cookie jars.
- Interceptors.
- Runtime resources.
- Authentication state.

This behavior must be explicit and documented.

---

## 3. Advanced ecosystem features

The following capabilities are part of the broader Dio ecosystem, but should be treated as optional integrations or separately configurable modules rather than mandatory core behavior.

### Caching

Provide an extensible HTTP cache integration.

Potential features:
- Memory cache.
- Disk cache.
- HTTP cache directives.
- Cache-control support.
- ETag validation.
- Last-Modified validation.
- Conditional requests.
- Cache invalidation.
- Custom cache storage.

Caching must respect HTTP semantics and must not cache unsafe responses by default.

### Retry middleware

Provide an optional retry interceptor or policy.

Features:
- Maximum attempts.
- Exponential backoff.
- Jitter.
- Retryable status codes.
- Retryable network failures.
- Retry-After handling.
- Idempotency awareness.
- Replayable request bodies.

Retries must not automatically repeat non-idempotent operations without an explicit policy.

### HTTP/2

Support HTTP/2 as a first-class protocol capability.

Features:
- ALPN negotiation.
- Multiplexed streams.
- Stream-level concurrency.
- Flow control.
- Connection reuse.
- Correct cancellation.
- HTTP/2-aware header handling.

### HTTP/3

Explore HTTP/3 as a later capability.

### Request inspection

Provide optional developer tooling:
- Structured request/response events.
- cURL command generation.
- Debug logging.
- Trace integration.
- Metrics and timing hooks.

Do not couple the core client to a graphical debugging interface.

### Observability

Provide integration points for:
- OpenTelemetry.
- Distributed tracing.
- Request correlation IDs.
- Metrics.
- Structured logging.

Keep observability integrations optional.

---

## 4. Python-specific API design

The public API should feel natural to Python developers.

Prefer:
- `Client` and `AsyncClient`.
- Context managers.
- Type hints.
- Python exceptions.
- Python logging.
- File-like objects.
- Async iterators.
- Callbacks or async callbacks where appropriate.
- Familiar naming conventions.

Avoid blindly reproducing Dart-specific APIs where Python has a better idiom.

Example of the intended overall experience:

```python
import hyperly

async def main():
    async with hyperly.AsyncClient(
        base_url="https://api.example.com",
        timeout=30,
    ) as client:

        client.add_interceptor(AuthInterceptor())

        token = hyperly.CancelToken()

        response = await client.post(
            "/documents",
            data=hyperly.FormData({
                "title": "Report",
                "file": hyperly.MultipartFile.from_path(
                    "report.pdf"
                ),
            }),
            cancel_token=token,
            on_upload_progress=upload_progress,
        )

        print(response.status_code)
        print(response.json())
```

The API shown is illustrative. Exact signatures should be designed and tested before being committed.

---

## 5. Rust implementation requirements

The Rust implementation must support the functional requirements without leaking unnecessary implementation complexity into Python.

Core responsibilities:
- HTTP execution.
- Connection pooling.
- HTTP/1.1 and HTTP/2.
- TLS.
- Request and response streaming.
- Timeouts.
- Cancellation.
- Backpressure.
- Multipart streaming.
- Redirects.
- Proxy support.
- Resource lifecycle.
- Concurrent request execution.

Initial technology candidates:
- PyO3 for Python bindings.
- Tokio for async execution.
- reqwest for an initial high-level HTTP engine.
- Hyper for lower-level control where needed.
- rustls for TLS.
- Maturin for packaging.

The architecture must allow replacing or bypassing high-level dependencies if future performance or functionality requirements justify it.

### Important Rust/Python boundary considerations

- Avoid copying large response bodies unnecessarily.
- Avoid converting large payloads repeatedly.
- Do not block the Python event loop.
- Define GIL release behavior for synchronous operations.
- Define asyncio interoperability for asynchronous operations.
- Propagate cancellation into the Rust networking layer.
- Ensure Python callbacks and exceptions are handled safely.
- Define ownership of response streams and file resources.
- Avoid exposing raw Rust implementation details unnecessarily.

---

## 6. Feature implementation priorities

Feature parity is the target, but development should be staged.

### P0 — Core HTTP client

- All standard HTTP methods.
- Client-level configuration.
- Per-request configuration.
- Base URL.
- Headers and query parameters.
- JSON, text, bytes, and stream responses.
- Response object.
- Error hierarchy.
- Connection pooling.
- Timeouts.
- Redirects.
- Sync and async clients.

### P1 — Dio's defining features

- Request/response/error interceptors.
- Queued interceptors.
- Request cancellation.
- Request and response transformers.
- Multipart FormData.
- MultipartFile.
- File uploads.
- File downloads.
- Upload and download progress.
- Configurable status validation.
- Query list serialization.
- Request metadata.
- Cookie jar.
- Authentication.
- Proxy configuration.
- TLS configuration.

### P2 — Production extensibility

- Custom transport adapters.
- Custom encoders and decoders.
- Client cloning.
- Advanced redirect controls.
- Retry middleware.
- Logging interceptor.
- Advanced cookie persistence.
- Certificate pinning.
- OpenTelemetry integration.
- Advanced connection-pool controls.

### P3 — Advanced protocol and ecosystem

- Full HTTP/2 support.
- HTTP/3 exploration.
- HTTP caching.
- Advanced observability.
- Advanced transport extensions.
- Additional performance optimizations.

The ordering is a proposed implementation sequence, not a restriction on the final feature set.

---

## 7. Feature parity acceptance criteria

Hyperly should not be considered feature-complete merely because it exposes similarly named methods.

For each Dio capability:

1. Identify its public behavior.
2. Define the equivalent Python API.
3. Define the underlying Rust implementation responsibility.
4. Document configuration and default behavior.
5. Test normal operation.
6. Test failures and edge cases.
7. Test concurrent behavior where relevant.
8. Test resource cleanup.
9. Test performance and memory behavior where relevant.
10. Document any deliberate differences from Dio.

Maintain a feature-parity matrix with:
- Dio feature.
- Hyperly equivalent.
- Public API status.
- Rust implementation status.
- Test status.
- Known differences.

**Definition of success:** A developer familiar with Flutter Dio should be able to move to Hyperly and find equivalent functionality for the major Dio workflows, while using idiomatic Python APIs and benefiting from the Rust-powered implementation.

Hyperly should aspire to be more than a minimal HTTP wrapper: it should be a comprehensive, extensible, production-grade HTTP client.