use crate::body::{Progress, Tracked};
use crate::connect::{ConnectLimit, Connecting, CONNECTING};
use crate::error::{map_body_error, map_reqwest_error, EngineError, Kind};
use crate::redirect::{destination, is_downgrade, is_redirect, next_method, strip, Policy};
use reqwest::header::{
    HeaderMap, HeaderName, HeaderValue, ACCEPT_ENCODING, AUTHORIZATION, LOCATION,
};
use reqwest::{Method, Url};
use std::future::Future;
use std::sync::{Arc, OnceLock};
use std::time::Duration;
use tokio::sync::{OwnedSemaphorePermit, Semaphore};
use tokio::time::{timeout_at, Instant};

pub struct SendSpec {
    pub method: String,
    pub url: String,
    pub headers: Vec<(String, Vec<u8>)>,
    /// Client credential headers: sent only to `scope_url`'s origin (everywhere without one).
    pub scoped_headers: Vec<(String, Vec<u8>)>,
    pub scope_url: Option<String>,
    pub body: Option<bytes::Bytes>,
    /// (total, connect, send, receive) in seconds.
    pub limits: Limits,
    pub redirects: Policy,
}

pub type Limits = (Option<f64>, Option<f64>, Option<f64>, Option<f64>);

pub struct Pool {
    pub max_idle_per_host: usize,
    pub idle_timeout: Option<Duration>,
}

/// `decoding` asks for compressed responses and decompresses them. The other client returns the
/// body and headers as sent: for HEAD and for callers who set their own Accept-Encoding.
///
/// Each is built on first use, on an engine thread: loading the system's trust store takes
/// milliseconds (far more on some systems) and must not block the caller's event loop.
pub struct Clients {
    pool: Pool,
    decoding: OnceLock<reqwest::Client>,
    raw: OnceLock<reqwest::Client>,
    /// Test builds only: stands in for the system's name lookup.
    #[cfg(test)]
    resolver: Option<Arc<dyn reqwest::dns::Resolve>>,
}

impl Clients {
    pub fn new(pool: Pool) -> Self {
        Clients {
            pool,
            decoding: OnceLock::new(),
            raw: OnceLock::new(),
            #[cfg(test)]
            resolver: None,
        }
    }

    fn get(&self, as_sent: bool, host: &str) -> Result<reqwest::Client, EngineError> {
        let slot = if as_sent { &self.raw } else { &self.decoding };
        if let Some(client) = slot.get() {
            return Ok(client.clone());
        }
        let mut builder = reqwest::Client::builder()
            .redirect(reqwest::redirect::Policy::none())
            .no_proxy()
            .pool_max_idle_per_host(self.pool.max_idle_per_host)
            .pool_idle_timeout(self.pool.idle_timeout)
            .connector_layer(ConnectLimit);
        #[cfg(test)]
        if let Some(resolver) = &self.resolver {
            builder = builder.dns_resolver(Arc::clone(resolver));
        }
        if as_sent {
            builder = builder.no_gzip().no_brotli().no_zstd().no_deflate();
        }
        let built = builder.build().map_err(|_| {
            EngineError::new(
                Kind::Transport,
                Some(host),
                "could not set up the HTTP client",
            )
        })?;
        Ok(slot.get_or_init(|| built).clone())
    }
}

/// Empties the request body of the hop in progress when `send` fails or is dropped (a cancel):
/// the connection may stay open for a while, but it no longer holds the data (FR-015a).
struct ReleaseBody(Option<Progress>);

impl Drop for ReleaseBody {
    fn drop(&mut self) {
        if let Some(progress) = &self.0 {
            progress.release();
        }
    }
}

/// What was asked for and the final response head that came back.
#[derive(Debug)]
pub struct Sent {
    pub response: reqwest::Response,
    /// Held until the body is finished with.
    pub slot: OwnedSemaphorePermit,
    pub host: String,
    /// The original request; later hops may differ.
    pub method: String,
    pub url: String,
    pub headers: Vec<(String, String)>,
    pub final_method: String,
    pub history: Vec<(u16, String, String)>,
    /// Still apply while the body is read.
    pub receive: Option<Duration>,
    pub deadline: Option<Instant>,
}

/// Absolute http(s) URL with a host; raised before any network activity.
pub fn parse_url(url: &str) -> Result<(Url, String), EngineError> {
    let u = Url::parse(url).map_err(|_| EngineError::invalid("malformed URL"))?;
    if u.scheme() != "http" && u.scheme() != "https" {
        return Err(EngineError::invalid("unsupported URL scheme"));
    }
    match u.host_str() {
        Some(h) if !h.is_empty() => {
            let h = h.to_owned();
            Ok((u, h))
        }
        _ => Err(EngineError::invalid("URL has no host")),
    }
}

/// Details never echo the offending value: header values may be secrets.
pub fn same_origin(url: &Url, scope: Option<&str>) -> bool {
    scope.is_none_or(|s| Url::parse(s).is_ok_and(|s| s.origin() == url.origin()))
}

fn header_map(headers: &[(String, Vec<u8>)]) -> Result<HeaderMap, EngineError> {
    let mut map = HeaderMap::with_capacity(headers.len());
    for (name, value) in headers {
        let name = HeaderName::from_bytes(name.as_bytes())
            .map_err(|_| EngineError::invalid("invalid header name"))?;
        let value = HeaderValue::from_bytes(value)
            .map_err(|_| EngineError::invalid("invalid header value"))?;
        map.append(name, value);
    }
    Ok(map)
}

fn duration(seconds: Option<f64>) -> Result<Option<Duration>, EngineError> {
    seconds
        .map(|s| {
            Duration::try_from_secs_f64(s).map_err(|_| EngineError::invalid("timeout out of range"))
        })
        .transpose()
}

/// How often the send and receive limits are looked at; the other two need no polling.
const TICK: Duration = Duration::from_millis(50);

/// Waits for the response head while enforcing the send, receive and total limits.
/// Send runs while the body is being taken and measures time without progress; receive runs
/// once no connect is under way and the body is handed over (spec FR-024).
async fn limited<T>(
    exchange: impl Future<Output = T>,
    connecting: &Connecting,
    body: Option<Progress>,
    send: Option<Duration>,
    receive: Option<Duration>,
    deadline: Option<Instant>,
    host: &str,
) -> Result<T, EngineError> {
    let started = Instant::now();
    let mut exchange = std::pin::pin!(exchange);
    let fail = |kind, detail| Err(EngineError::new(kind, Some(host), detail));
    loop {
        let now = Instant::now();
        let mut wake = deadline;
        if send.is_some() || receive.is_some() {
            wake = Some(wake.map_or(now + TICK, |w| w.min(now + TICK)));
        }
        let done = match wake {
            Some(at) => timeout_at(at, &mut exchange).await.ok(),
            None => Some((&mut exchange).await),
        };
        if let Some(value) = done {
            return Ok(value);
        }
        let now = Instant::now();
        if deadline.is_some_and(|d| now >= d) {
            return fail(Kind::Deadline, "total deadline exceeded");
        }
        let sending = body.as_ref().map(Progress::get);
        if let (Some(limit), Some(s)) = (send, sending) {
            if s.done.is_none() && s.last_pull.is_some_and(|last| now >= last + limit) {
                return fail(Kind::SendTimeout, "sending stalled");
            }
        }
        if let Some(limit) = receive {
            let handed_over = match sending {
                Some(s) => s.done,
                None => Some(started),
            };
            if let Some(since) = handed_over.filter(|_| !connecting.in_progress()) {
                let since = since.max(connecting.finished_at().unwrap_or(since));
                if now >= since + limit {
                    return fail(Kind::ReceiveTimeout, "no response in time");
                }
            }
        }
    }
}

/// One request, one response head; the body is left unread.
/// Waits for a free request slot. The wait counts toward the connect limit and the deadline.
async fn slot(
    slots: Arc<Semaphore>,
    connect: Option<Duration>,
    deadline: Option<Instant>,
    host: &str,
) -> Result<OwnedSemaphorePermit, EngineError> {
    let by_connect = connect.map(|limit| Instant::now() + limit);
    let (until, kind, detail) = match (by_connect, deadline) {
        (Some(c), Some(d)) if c < d => (Some(c), Kind::ConnectTimeout, "no free request slot"),
        (_, Some(d)) => (Some(d), Kind::Deadline, "total deadline exceeded"),
        (c, None) => (c, Kind::ConnectTimeout, "no free request slot"),
    };
    let wait = slots.acquire_owned();
    let permit = match until {
        Some(at) => timeout_at(at, wait)
            .await
            .map_err(|_| EngineError::new(kind, Some(host), detail))?,
        None => wait.await,
    };
    // the semaphore is closed with the client
    permit.map_err(|_| EngineError::new(Kind::Closed, Some(host), "client is closed"))
}

pub async fn send(
    clients: &Clients,
    slots: Arc<Semaphore>,
    spec: SendSpec,
) -> Result<Sent, EngineError> {
    let (url, host) = parse_url(&spec.url)?;
    let method = Method::from_bytes(spec.method.as_bytes())
        .map_err(|_| EngineError::invalid("invalid method"))?;
    let headers = header_map(&spec.headers)?;
    let mut scoped = header_map(&spec.scoped_headers)?;
    if !same_origin(&url, spec.scope_url.as_deref()) {
        scoped.clear();
    }
    if !url.username().is_empty() || url.password().is_some() {
        scoped.remove(AUTHORIZATION); // credentials in the URL are the more specific ones
    }
    let (total, connect, send_limit, receive) = spec.limits;
    let (connect, send_limit, receive) = (
        duration(connect)?,
        duration(send_limit)?,
        duration(receive)?,
    );
    let deadline = duration(total)?.map(|d| Instant::now() + d);
    let waiting = Instant::now();
    let permit = slot(slots, connect, deadline, &host).await?;
    // The first hop's connect limit is what the wait for a slot left over.
    let mut hop_connect = connect.map(|limit| limit.saturating_sub(waiting.elapsed()));
    let client_only: Vec<HeaderName> = scoped.keys().cloned().collect();
    // The builder turns `user:password@` into Authorization; an explicit header replaces it.
    let first = clients
        .get(
            method == Method::HEAD || headers.contains_key(ACCEPT_ENCODING),
            &host,
        )?
        .request(method, url)
        .headers(scoped)
        .headers(headers)
        .build()
        .map_err(|e| map_reqwest_error(&e, &host))?;
    let (mut method, mut url) = (first.method().clone(), first.url().clone());
    let mut headers = first.headers().clone();
    let original = (method.to_string(), url.to_string(), pairs(&headers));
    let mut body = spec.body;
    let mut release = ReleaseBody(None);
    let mut host = host;
    let mut history = Vec::new();
    let policy = spec.redirects;

    loop {
        let as_sent = method == Method::HEAD || headers.contains_key(ACCEPT_ENCODING);
        let client = clients.get(as_sent, &host)?;
        let mut request = reqwest::Request::new(method.clone(), url.clone());
        *request.headers_mut() = headers.clone();
        let mut progress = None;
        if let Some(body) = body.clone() {
            // An empty body is never polled, so it has no send phase to track.
            *request.body_mut() = Some(if body.is_empty() {
                body.into()
            } else {
                let (tracked, sending) = Tracked::new(body);
                progress = Some(sending);
                reqwest::Body::wrap(tracked)
            });
        }
        release.0.clone_from(&progress); // a hop that is replaced, or a send that ends, gives its body up
        let connecting = Connecting::new(std::mem::replace(&mut hop_connect, connect));
        let exchange = CONNECTING.scope(Arc::clone(&connecting), client.execute(request));
        let mut response = limited(
            exchange,
            &connecting,
            progress,
            send_limit,
            receive,
            deadline,
            &host,
        )
        .await?
        .map_err(|e| map_reqwest_error(&e, &host))?;

        let status = response.status().as_u16();
        if !policy.follow || !is_redirect(status) {
            release.0 = None; // a response is coming back: the body may still be on its way
            return Ok(Sent {
                response,
                slot: permit,
                host,
                method: original.0,
                url: original.1,
                headers: original.2,
                final_method: method.to_string(),
                history,
                receive,
                deadline,
            });
        }
        let refuse = |detail, history| {
            let mut e = EngineError::new(Kind::Redirect, Some(&host), detail);
            e.history = history;
            e
        };
        let location = response.headers().get(LOCATION).map(HeaderValue::as_bytes);
        let to = match destination(&url, location) {
            Ok(to) => to,
            Err(detail) => return Err(refuse(detail, history)),
        };
        history.push((status, url.to_string(), to.to_string()));
        if history.len() > policy.max as usize {
            return Err(refuse("too many redirects", history));
        }
        if is_downgrade(&url, &to) && !policy.allow_downgrade {
            return Err(refuse("refused a redirect from https to http", history));
        }
        let (next, drop_body) = next_method(status, &method);
        strip(&mut headers, &url, &to, drop_body, &policy);
        // Client credentials never leave the base URL's origin, whatever redirects may forward.
        if !same_origin(&to, spec.scope_url.as_deref()) {
            for name in &client_only {
                headers.remove(name);
            }
        }
        if drop_body {
            body = None;
        }
        drain(&mut response, &host, receive, deadline).await;
        host = to.host_str().unwrap_or_default().to_owned();
        (method, url) = (next, to);
    }
}

/// Reads a small redirect body so the connection can be reused; a large one is abandoned.
async fn drain(
    response: &mut reqwest::Response,
    host: &str,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) {
    const MOST: usize = 64 * 1024;
    if response.content_length().is_some_and(|n| n > MOST as u64) {
        return;
    }
    let mut read = 0;
    while let Ok(Some(chunk)) = read_chunk(response, host, receive, deadline).await {
        read += chunk.len();
        if read > MOST {
            return;
        }
    }
}

fn latin1(b: &[u8]) -> String {
    b.iter().map(|&c| c as char).collect()
}

pub fn pairs(headers: &HeaderMap) -> Vec<(String, String)> {
    headers
        .iter()
        .map(|(k, v)| (k.as_str().to_owned(), latin1(v.as_bytes())))
        .collect()
}

/// The server's reason phrase when it differs from the standard one.
pub fn reason(response: &reqwest::Response) -> String {
    match response.extensions().get::<hyper::ext::ReasonPhrase>() {
        Some(custom) => latin1(custom.as_bytes()),
        None => response
            .status()
            .canonical_reason()
            .unwrap_or("")
            .to_owned(),
    }
}

/// The next piece of the body, within the receive limit and the deadline. Time the caller
/// spends between calls counts toward neither limit's idle time.
pub async fn read_chunk(
    response: &mut reqwest::Response,
    host: &str,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) -> Result<Option<bytes::Bytes>, EngineError> {
    // `timeout_at` polls the read first, so data already waiting would slip past the deadline.
    if deadline.is_some_and(|d| Instant::now() >= d) {
        return Err(EngineError::new(
            Kind::Deadline,
            Some(host),
            "total deadline exceeded",
        ));
    }
    let idle = receive.map(|limit| Instant::now() + limit);
    let (at, kind, detail) = match (idle, deadline) {
        (Some(i), Some(d)) if i < d => (Some(i), Kind::ReceiveTimeout, "the body stalled"),
        (_, Some(d)) => (Some(d), Kind::Deadline, "total deadline exceeded"),
        (i, None) => (i, Kind::ReceiveTimeout, "the body stalled"),
    };
    let chunk = match at {
        Some(at) => timeout_at(at, response.chunk())
            .await
            .map_err(|_| EngineError::new(kind, Some(host), detail))?,
        None => response.chunk().await,
    };
    chunk.map_err(|e| map_body_error(&e, host))
}

pub async fn read_all(
    mut response: reqwest::Response,
    host: &str,
    max_size: Option<u64>,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) -> Result<Vec<u8>, EngineError> {
    let max = max_size.unwrap_or(u64::MAX);
    let too_large = || EngineError::new(Kind::TooLarge, Some(host), "body exceeds max_body_size");
    if response.content_length().is_some_and(|n| n > max) {
        return Err(too_large());
    }
    let mut body = Vec::new();
    while let Some(chunk) = read_chunk(&mut response, host, receive, deadline).await? {
        if (body.len() + chunk.len()) as u64 > max {
            return Err(too_large());
        }
        body.extend_from_slice(&chunk);
    }
    Ok(body)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::runtime::runtime;

    fn spec(method: &str, header: (&str, &[u8])) -> SendSpec {
        SendSpec {
            method: method.into(),
            url: "http://127.0.0.1:1/".into(),
            headers: vec![(header.0.into(), header.1.to_vec())],
            scoped_headers: vec![],
            scope_url: None,
            body: None,
            limits: (None, None, None, None),
            redirects: Policy {
                follow: false,
                max: 0,
                allow_downgrade: false,
                allow_cross_origin_auth: false,
                sensitive: vec![],
            },
        }
    }

    fn pool() -> Pool {
        Pool {
            max_idle_per_host: 1,
            idle_timeout: None,
        }
    }

    #[test]
    fn a_slot_is_released_on_drop_and_refused_after_close() {
        let slots = Arc::new(Semaphore::new(1));
        let take = |limit_ms| {
            let limit = Some(Duration::from_millis(limit_ms));
            runtime().block_on(slot(Arc::clone(&slots), limit, None, "h"))
        };
        let held = take(100).unwrap();
        assert_eq!(take(20).unwrap_err().kind, Kind::ConnectTimeout);
        drop(held);
        drop(take(100).unwrap());
        slots.close();
        assert_eq!(take(100).unwrap_err().kind, Kind::Closed);
    }

    /// A name lookup that cannot be stopped, like the system's: it runs on a blocking thread
    /// until the gate opens, whatever happens to the request that asked for it.
    struct Gate {
        open: std::sync::Mutex<bool>,
        changed: std::sync::Condvar,
        running: std::sync::atomic::AtomicUsize,
    }

    struct GateResolver(Arc<Gate>);

    impl reqwest::dns::Resolve for GateResolver {
        fn resolve(&self, _: reqwest::dns::Name) -> reqwest::dns::Resolving {
            let gate = Arc::clone(&self.0);
            Box::pin(async move {
                tokio::task::spawn_blocking(move || {
                    gate.running
                        .fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                    let mut open = gate.open.lock().unwrap();
                    while !*open {
                        open = gate.changed.wait(open).unwrap();
                    }
                    gate.running
                        .fetch_sub(1, std::sync::atomic::Ordering::SeqCst);
                })
                .await
                .ok();
                Err("lookup released".into())
            })
        }
    }

    #[test]
    fn a_cancel_returns_the_call_and_the_slot_while_a_name_lookup_keeps_running() {
        use crate::cancel::{race, Raced};
        use std::sync::atomic::Ordering::SeqCst;
        use tokio_util::sync::CancellationToken;

        let gate = Arc::new(Gate {
            open: std::sync::Mutex::new(false),
            changed: std::sync::Condvar::new(),
            running: std::sync::atomic::AtomicUsize::new(0),
        });
        let mut clients = Clients::new(pool());
        clients.resolver = Some(Arc::new(GateResolver(Arc::clone(&gate))));
        let slots = Arc::new(Semaphore::new(1));
        let token = CancellationToken::new();
        let mut request = spec("GET", ("x-a", b"1"));
        request.url = "http://lookup.test/".into();

        let (raced, took) = runtime().block_on(async {
            let canceller = {
                let (token, gate) = (token.clone(), Arc::clone(&gate));
                tokio::spawn(async move {
                    while gate.running.load(SeqCst) == 0 {
                        tokio::time::sleep(Duration::from_millis(5)).await;
                    }
                    token.cancel(); // the lookup is under way
                    Instant::now()
                })
            };
            let raced = race(Some(&token), send(&clients, Arc::clone(&slots), request)).await;
            let returned = Instant::now();
            (
                raced,
                returned.saturating_duration_since(canceller.await.unwrap()),
            )
        });
        assert!(matches!(raced, Raced::Cancelled));
        assert!(took < Duration::from_millis(100), "returned after {took:?}");
        assert_eq!(slots.available_permits(), 1, "the slot is free at once");
        assert_eq!(gate.running.load(SeqCst), 1, "the lookup is still running");

        *gate.open.lock().unwrap() = true;
        gate.changed.notify_all();
        let until = std::time::Instant::now() + Duration::from_secs(2);
        while gate.running.load(SeqCst) != 0 {
            assert!(std::time::Instant::now() < until, "the lookup never ended");
            std::thread::sleep(Duration::from_millis(5));
        }
    }

    #[test]
    fn build_clients_succeeds() {
        let clients = Clients::new(pool());
        for as_sent in [false, true] {
            clients.get(as_sent, "h").unwrap();
        }
    }

    #[test]
    fn parse_url_rejects_bad_input() {
        for bad in ["nope", "ftp://x/", "http://", "/relative"] {
            assert_eq!(parse_url(bad).unwrap_err().kind, Kind::Invalid, "{bad}");
        }
        assert_eq!(parse_url("https://u:p@h.test/a?b=c").unwrap().1, "h.test");
    }

    #[test]
    fn origin_is_scheme_host_and_port() {
        let u = |s: &str| Url::parse(s).unwrap();
        let base = Some("https://h.test/api");
        assert!(same_origin(&u("https://H.test:443/other"), base));
        for other in [
            "http://h.test/",
            "https://h.test:8443/",
            "https://sub.h.test/",
        ] {
            assert!(!same_origin(&u(other), base), "{other}");
        }
        assert!(same_origin(&u("http://anything.test/"), None));
        assert!(!same_origin(&u("https://h.test/"), Some("not a url")));
    }

    #[test]
    fn bad_method_or_header_is_refused_before_io() {
        let clients = Clients::new(pool());
        for bad in [
            spec("", ("x", b"1")),
            spec("GE T", ("x", b"1")),
            spec("GET", ("bad name", b"1")),
            spec("GET", ("x", b"secret\r\nInjected: 1")),
        ] {
            // Port 1 is closed: reaching the network would give a Connect error instead.
            let slots = Arc::new(Semaphore::new(1));
            let e = runtime().block_on(send(&clients, slots, bad)).unwrap_err();
            assert_eq!(e.kind, Kind::Invalid);
            assert!(!e.message.contains("secret"));
        }
    }
}

#[cfg(test)]
mod tls_tests {
    #[test]
    fn pq_hybrid_enabled() {
        let p = rustls::crypto::aws_lc_rs::default_provider();
        let names: Vec<String> = p
            .kx_groups
            .iter()
            .map(|g| format!("{:?}", g.name()))
            .collect();
        assert!(
            names.iter().any(|n| n.contains("X25519MLKEM768")),
            "groups: {names:?}"
        );
    }
}
