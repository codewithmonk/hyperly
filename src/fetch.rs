use crate::error::{map_reqwest_error, EngineError, Kind};
use std::time::Duration;

pub struct Fetched {
    pub status: u16,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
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
pub fn parse_url(url: &str) -> Result<(reqwest::Url, String), EngineError> {
    let u = reqwest::Url::parse(url).map_err(|_| EngineError::invalid("malformed URL"))?;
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

fn latin1(b: &[u8]) -> String {
    b.iter().map(|&c| c as char).collect()
}

pub async fn fetch(
    client: &reqwest::Client,
    url: &str,
    timeout: f64,
    max_body_size: u64,
) -> Result<Fetched, EngineError> {
    let (u, host) = parse_url(url)?;
    let timeout = Duration::try_from_secs_f64(timeout)
        .map_err(|_| EngineError::invalid("timeout out of range"))?;
    let mut resp = client
        .get(u)
        .timeout(timeout)
        .send()
        .await
        .map_err(|e| map_reqwest_error(&e, &host))?;
    if resp.content_length().is_some_and(|n| n > max_body_size) {
        return Err(EngineError::new(
            Kind::TooLarge,
            Some(&host),
            "body exceeds max_body_size",
        ));
    }
    let status = resp.status().as_u16();
    let headers = resp
        .headers()
        .iter()
        .map(|(k, v)| (k.as_str().to_owned(), latin1(v.as_bytes())))
        .collect();
    let mut body = Vec::new();
    while let Some(chunk) = resp
        .chunk()
        .await
        .map_err(|e| map_reqwest_error(&e, &host))?
    {
        if (body.len() + chunk.len()) as u64 > max_body_size {
            return Err(EngineError::new(
                Kind::TooLarge,
                Some(&host),
                "body exceeds max_body_size",
            ));
        }
        body.extend_from_slice(&chunk);
    }
    Ok(Fetched {
        status,
        headers,
        body,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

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
