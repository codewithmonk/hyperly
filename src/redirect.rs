//! Redirect rules (spec FR-026 to FR-029). reqwest's own handling cannot meet them
//! (research section 3), so the engine follows hops itself.

use reqwest::header::{
    HeaderMap, HeaderName, AUTHORIZATION, CONTENT_ENCODING, CONTENT_LANGUAGE, CONTENT_LENGTH,
    CONTENT_LOCATION, CONTENT_TYPE, COOKIE, HOST, PROXY_AUTHORIZATION, TRANSFER_ENCODING,
};
use reqwest::{Method, Url};

pub struct Policy {
    pub follow: bool,
    pub max: u32,
    pub allow_downgrade: bool,
    pub allow_cross_origin_auth: bool,
    /// Lowercase header names the developer marked, on top of the fixed three.
    pub sensitive: Vec<String>,
}

pub fn is_redirect(status: u16) -> bool {
    matches!(status, 301 | 302 | 303 | 307 | 308)
}

/// The destination of a hop, without any user info. The error is a fixed phrase: a
/// `Location` value may carry secrets.
pub fn destination(from: &Url, location: Option<&[u8]>) -> Result<Url, &'static str> {
    let location = location.ok_or("redirect without a Location")?;
    let text = std::str::from_utf8(location).map_err(|_| "malformed Location")?;
    let mut to = from.join(text).map_err(|_| "malformed Location")?;
    if !matches!(to.scheme(), "http" | "https") {
        return Err("redirect to a scheme other than http or https");
    }
    if to.host_str().is_none_or(str::is_empty) {
        return Err("redirect without a host");
    }
    let _ = to.set_username("");
    let _ = to.set_password(None);
    Ok(to)
}

/// The next method, and whether the body is dropped.
pub fn next_method(status: u16, method: &Method) -> (Method, bool) {
    match status {
        303 if method == Method::HEAD => (Method::HEAD, true),
        303 => (Method::GET, true),
        301 | 302 if method == Method::POST => (Method::GET, true),
        _ => (method.clone(), false),
    }
}

/// Removes, for this hop and all later ones, what must not travel with it.
pub fn strip(headers: &mut HeaderMap, from: &Url, to: &Url, drop_body: bool, policy: &Policy) {
    headers.remove(HOST); // a caller's Host header names the old server
    if drop_body {
        for name in [
            CONTENT_TYPE,
            CONTENT_LENGTH,
            CONTENT_ENCODING,
            CONTENT_LANGUAGE,
            CONTENT_LOCATION,
            TRANSFER_ENCODING,
        ] {
            headers.remove(name);
        }
    }
    if from.origin() != to.origin() && !policy.allow_cross_origin_auth {
        for name in [AUTHORIZATION, COOKIE, PROXY_AUTHORIZATION] {
            headers.remove(name);
        }
        for name in &policy.sensitive {
            if let Ok(name) = HeaderName::from_bytes(name.as_bytes()) {
                headers.remove(name);
            }
        }
    }
}

pub fn is_downgrade(from: &Url, to: &Url) -> bool {
    from.scheme() == "https" && to.scheme() == "http"
}

#[cfg(test)]
mod tests {
    use super::*;

    fn url(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    #[test]
    fn method_rules() {
        let next = |status, method: Method| next_method(status, &method);
        assert_eq!(next(303, Method::POST), (Method::GET, true));
        assert_eq!(next(303, Method::PUT), (Method::GET, true));
        assert_eq!(next(303, Method::HEAD), (Method::HEAD, true));
        for status in [301, 302] {
            assert_eq!(next(status, Method::POST), (Method::GET, true));
            assert_eq!(next(status, Method::PUT), (Method::PUT, false));
        }
        for status in [307, 308] {
            assert_eq!(next(status, Method::POST), (Method::POST, false));
        }
    }

    #[test]
    fn destinations() {
        let from = url("https://h.test/a/b?q=1");
        let to = |l: &str| destination(&from, Some(l.as_bytes()));
        assert_eq!(to("c").unwrap().as_str(), "https://h.test/a/c");
        assert_eq!(to("//o.test/x").unwrap().as_str(), "https://o.test/x");
        assert_eq!(to("http://u:p@o.test/").unwrap().as_str(), "http://o.test/");
        for bad in ["ftp://o.test/", "http://[bad", "mailto:a@b.test"] {
            assert!(to(bad).is_err(), "{bad}");
        }
        assert!(destination(&from, None).is_err());
        assert!(destination(&from, Some(b"\xff")).is_err());
    }

    #[test]
    fn stripping_and_downgrade() {
        let policy = Policy {
            follow: true,
            max: 5,
            allow_downgrade: false,
            allow_cross_origin_auth: false,
            sensitive: vec!["x-api-key".into()],
        };
        let mut headers = HeaderMap::new();
        for name in [
            "authorization",
            "cookie",
            "x-api-key",
            "x-other",
            "host",
            "content-type",
        ] {
            headers.insert(HeaderName::from_static(name), "v".parse().unwrap());
        }
        let (secure, plain) = (url("https://h.test/"), url("http://h.test/"));
        strip(
            &mut headers,
            &secure,
            &url("https://h.test/b"),
            false,
            &policy,
        );
        assert!(headers.contains_key("authorization") && !headers.contains_key("host"));
        strip(&mut headers, &secure, &plain, true, &policy);
        assert_eq!(headers.keys().collect::<Vec<_>>(), ["x-other"]);
        assert!(is_downgrade(&secure, &plain) && !is_downgrade(&plain, &secure));
    }
}
