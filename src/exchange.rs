use crate::error::{map_reqwest_error, EngineError, Kind};
use reqwest::header::{HeaderMap, HeaderName, HeaderValue, AUTHORIZATION};
use reqwest::{Method, Url};
use std::time::Duration;

pub struct SendSpec {
    pub method: String,
    pub url: String,
    pub headers: Vec<(String, Vec<u8>)>,
    /// Client credential headers: sent only to `scope_url`'s origin (everywhere without one).
    pub scoped_headers: Vec<(String, Vec<u8>)>,
    pub scope_url: Option<String>,
    pub body: Option<Vec<u8>>,
    pub timeout: Option<f64>,
}

pub fn build_client() -> Result<reqwest::Client, reqwest::Error> {
    reqwest::Client::builder()
        .redirect(reqwest::redirect::Policy::none())
        .no_proxy()
        .pool_max_idle_per_host(16)
        .pool_idle_timeout(Duration::from_secs(30))
        .build()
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

/// One request, one response head; the body is left unread.
pub async fn send(
    client: &reqwest::Client,
    spec: SendSpec,
) -> Result<(reqwest::Response, String), EngineError> {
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
    // The builder turns `user:password@` into Authorization; an explicit header replaces it.
    let mut request = client.request(method, url).headers(scoped).headers(headers);
    if let Some(body) = spec.body {
        request = request.body(body);
    }
    if let Some(seconds) = spec.timeout {
        let timeout = Duration::try_from_secs_f64(seconds)
            .map_err(|_| EngineError::invalid("timeout out of range"))?;
        request = request.timeout(timeout);
    }
    let response = request
        .send()
        .await
        .map_err(|e| map_reqwest_error(&e, &host))?;
    Ok((response, host))
}

pub fn latin1(b: &[u8]) -> String {
    b.iter().map(|&c| c as char).collect()
}

pub async fn read_all(
    mut response: reqwest::Response,
    host: &str,
    max_size: Option<u64>,
) -> Result<Vec<u8>, EngineError> {
    let max = max_size.unwrap_or(u64::MAX);
    let too_large = || EngineError::new(Kind::TooLarge, Some(host), "body exceeds max_body_size");
    if response.content_length().is_some_and(|n| n > max) {
        return Err(too_large());
    }
    let mut body = Vec::new();
    while let Some(chunk) = response
        .chunk()
        .await
        .map_err(|e| map_reqwest_error(&e, host))?
    {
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
            timeout: None,
        }
    }

    #[test]
    fn build_client_succeeds() {
        build_client().unwrap();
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
        let client = build_client().unwrap();
        for bad in [
            spec("", ("x", b"1")),
            spec("GE T", ("x", b"1")),
            spec("GET", ("bad name", b"1")),
            spec("GET", ("x", b"secret\r\nInjected: 1")),
        ] {
            // Port 1 is closed: reaching the network would give a Connect error instead.
            let e = runtime().block_on(send(&client, bad)).unwrap_err();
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
