use crate::connect::ConnectTimedOut;
use pyo3::exceptions::{PyException, PyTimeoutError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDict, PyTuple, PyType};
use pyo3::{create_exception, PyTypeInfo};

create_exception!(hyperly, HyperlyError, PyException);
create_exception!(hyperly, InvalidRequestError, HyperlyError);
create_exception!(hyperly, BodyTooLargeError, HyperlyError);
create_exception!(hyperly, EncodingError, InvalidRequestError);
create_exception!(hyperly, DecodingError, HyperlyError);
create_exception!(hyperly, TransportError, HyperlyError);
create_exception!(hyperly, DnsError, TransportError);
create_exception!(hyperly, ConnectError, TransportError);
create_exception!(hyperly, TlsError, ConnectError);
create_exception!(hyperly, StatusError, HyperlyError);
create_exception!(hyperly, RedirectError, HyperlyError);
create_exception!(hyperly, StreamError, HyperlyError);
create_exception!(hyperly, ClientClosedError, HyperlyError);
// A request stopped by its cancel token. Outside the transport and timeout branches (FR-011).
create_exception!(hyperly, RequestCancelled, HyperlyError);

static TIMEOUT: PyOnceLock<Py<PyType>> = PyOnceLock::new();

/// The four limits, as subclasses of `TimeoutError`.
const LIMITS: [&str; 4] = [
    "ConnectTimeout",
    "SendTimeout",
    "ReceiveTimeout",
    "DeadlineExceeded",
];
static LIMIT_TYPES: PyOnceLock<Vec<Py<PyType>>> = PyOnceLock::new();

fn limit_type(py: Python<'_>, index: usize) -> PyResult<&Bound<'_, PyType>> {
    let types = LIMIT_TYPES.get_or_try_init(py, || -> PyResult<Vec<Py<PyType>>> {
        LIMITS
            .iter()
            .map(|name| {
                let bases = PyTuple::new(py, [timeout_type(py)?])?;
                let ns = PyDict::new(py);
                ns.set_item("__module__", "hyperly")?;
                let t = PyType::type_object(py).call1((*name, bases, ns))?;
                Ok(t.cast_into::<PyType>()?.unbind())
            })
            .collect()
    })?;
    Ok(types[index].bind(py))
}

/// `hyperly.TimeoutError`: a `TransportError` that is also the builtin `TimeoutError`.
fn timeout_type(py: Python<'_>) -> PyResult<&Bound<'_, PyType>> {
    Ok(TIMEOUT
        .get_or_try_init(py, || -> PyResult<Py<PyType>> {
            let bases = PyTuple::new(
                py,
                [
                    TransportError::type_object(py),
                    PyTimeoutError::type_object(py),
                ],
            )?;
            let ns = PyDict::new(py);
            ns.set_item("__module__", "hyperly")?;
            let t = PyType::type_object(py).call1(("TimeoutError", bases, ns))?;
            Ok(t.cast_into::<PyType>()?.unbind())
        })?
        .bind(py))
}

#[derive(Debug, Clone, PartialEq)]
pub enum Kind {
    Invalid,
    TooLarge,
    Dns,
    Connect,
    Tls,
    Timeout,
    ConnectTimeout,
    SendTimeout,
    ReceiveTimeout,
    Deadline,
    Transport,
    Decoding,
    Redirect,
    Closed,
    /// The request's cancel token fired. The message never carries the reason (FR-012).
    #[cfg_attr(
        not(test),
        expect(
            dead_code,
            reason = "the engine constructs it from the next phase (T012)"
        )
    )]
    Cancelled,
    /// Misuse with no class of its own, such as a client carried across `fork`.
    Misuse,
}

/// Engine failure with no Python types, so the core is testable without an interpreter.
/// `message` is built from category and host only (FR-009).
#[derive(Debug, Clone, PartialEq)]
pub struct EngineError {
    pub kind: Kind,
    pub host: Option<String>,
    pub message: String,
    /// (status, URL requested, destination) per hop; redirect errors only.
    pub history: Vec<(u16, String, String)>,
}

impl EngineError {
    pub fn new(kind: Kind, host: Option<&str>, detail: &str) -> Self {
        let category = category(&kind);
        let message = match host {
            Some(h) => format!("{category} error for host '{h}': {detail}"),
            None => format!("{category} error: {detail}"),
        };
        EngineError {
            kind,
            host: host.map(str::to_owned),
            message,
            history: Vec::new(),
        }
    }

    pub fn invalid(detail: &str) -> Self {
        Self::new(Kind::Invalid, None, detail)
    }

    pub fn into_pyerr(self, py: Python<'_>) -> PyErr {
        let cat = category(&self.kind);
        let built: PyResult<Bound<'_, PyAny>> = (|| {
            let ty: Bound<'_, PyType> = match self.kind {
                Kind::Invalid => InvalidRequestError::type_object(py),
                Kind::TooLarge => BodyTooLargeError::type_object(py),
                Kind::Dns => DnsError::type_object(py),
                Kind::Connect => ConnectError::type_object(py),
                Kind::Tls => TlsError::type_object(py),
                Kind::Timeout => timeout_type(py)?.clone(),
                Kind::ConnectTimeout => limit_type(py, 0)?.clone(),
                Kind::SendTimeout => limit_type(py, 1)?.clone(),
                Kind::ReceiveTimeout => limit_type(py, 2)?.clone(),
                Kind::Deadline => limit_type(py, 3)?.clone(),
                Kind::Transport => TransportError::type_object(py),
                Kind::Decoding => DecodingError::type_object(py),
                Kind::Redirect => RedirectError::type_object(py),
                Kind::Closed => ClientClosedError::type_object(py),
                Kind::Cancelled => RequestCancelled::type_object(py),
                Kind::Misuse => HyperlyError::type_object(py),
            };
            let e = ty.call1((&self.message,))?;
            e.setattr("category", cat)?;
            e.setattr("host", self.host.as_deref())?;
            e.setattr("message", &self.message)?;
            if self.kind == Kind::Redirect {
                e.setattr("history", &self.history)?;
            }
            Ok(e)
        })();
        match built {
            Ok(e) => PyErr::from_value(e),
            Err(e) => e,
        }
    }
}

fn category(kind: &Kind) -> &'static str {
    match kind {
        Kind::Invalid => "invalid_request",
        Kind::TooLarge => "body_too_large",
        Kind::Dns => "dns",
        Kind::Connect => "connect",
        Kind::Tls => "tls",
        Kind::Timeout
        | Kind::ConnectTimeout
        | Kind::SendTimeout
        | Kind::ReceiveTimeout
        | Kind::Deadline => "timeout",
        Kind::Transport => "transport",
        Kind::Decoding => "decoding",
        Kind::Redirect => "redirect",
        Kind::Closed | Kind::Misuse => "closed",
        Kind::Cancelled => "cancelled",
    }
}

/// A body-read failure that did not come from the connection is the decompressor's
/// (research Spike S2: reqwest flags both as `is_decode`).
pub fn map_body_error(e: &reqwest::Error, host: &str) -> EngineError {
    let mut source = std::error::Error::source(e);
    let (mut io, mut connection) = (false, false);
    while let Some(cause) = source {
        io |= cause.downcast_ref::<std::io::Error>().is_some();
        connection |= cause.downcast_ref::<hyper::Error>().is_some();
        source = cause.source();
    }
    if io && !connection && !e.is_timeout() {
        EngineError::new(Kind::Decoding, Some(host), "the compressed body is damaged")
    } else {
        map_reqwest_error(e, host)
    }
}

/// rustls errors arrive wrapped in `io::Error`s, whose `source()` skips the wrapped value.
fn is_tls(e: &(dyn std::error::Error + 'static)) -> bool {
    if e.downcast_ref::<rustls::Error>().is_some() {
        return true;
    }
    match e.downcast_ref::<std::io::Error>() {
        Some(io) => io.get_ref().is_some_and(|inner| is_tls(inner)),
        None => e.source().is_some_and(is_tls),
    }
}

fn is_connect_limit(e: &(dyn std::error::Error + 'static)) -> bool {
    e.downcast_ref::<ConnectTimedOut>().is_some() || e.source().is_some_and(is_connect_limit)
}

/// Order matters: a connect timeout is both `is_timeout` and `is_connect`.
pub fn map_reqwest_error(e: &reqwest::Error, host: &str) -> EngineError {
    let (kind, detail) = if is_connect_limit(e) {
        (Kind::ConnectTimeout, "connect timed out")
    } else if e.is_timeout() {
        (Kind::Timeout, "request timed out")
    } else if e.is_dns() {
        (Kind::Dns, "name resolution failed")
    } else if is_tls(e) {
        (Kind::Tls, "TLS failed")
    } else if e.is_connect() {
        (Kind::Connect, "connection failed")
    } else {
        (Kind::Transport, "request failed")
    };
    EngineError::new(kind, Some(host), detail)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let py = m.py();
    m.add("HyperlyError", py.get_type::<HyperlyError>())?;
    m.add("InvalidRequestError", py.get_type::<InvalidRequestError>())?;
    m.add("BodyTooLargeError", py.get_type::<BodyTooLargeError>())?;
    m.add("TransportError", py.get_type::<TransportError>())?;
    m.add("DecodingError", py.get_type::<DecodingError>())?;
    m.add("DnsError", py.get_type::<DnsError>())?;
    m.add("EncodingError", py.get_type::<EncodingError>())?;
    m.add("ConnectError", py.get_type::<ConnectError>())?;
    m.add("TlsError", py.get_type::<TlsError>())?;
    m.add("StatusError", py.get_type::<StatusError>())?;
    m.add("RedirectError", py.get_type::<RedirectError>())?;
    m.add("StreamError", py.get_type::<StreamError>())?;
    m.add("ClientClosedError", py.get_type::<ClientClosedError>())?;
    m.add("RequestCancelled", py.get_type::<RequestCancelled>())?;
    // Defaults for every error; the client fills them in where a request or response exists.
    let base = py.get_type::<HyperlyError>();
    base.setattr("request", py.None())?;
    base.setattr("response", py.None())?;
    base.setattr("history", PyTuple::empty(py))?;
    py.get_type::<RequestCancelled>()
        .setattr("reason", py.None())?;
    m.add("TimeoutError", timeout_type(py)?)?;
    for (index, name) in LIMITS.iter().enumerate() {
        m.add(*name, limit_type(py, index)?)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitise_keeps_host_only() {
        let e = EngineError::new(Kind::Dns, Some("example.test"), "name resolution failed");
        assert!(e.message.contains("example.test") && e.message.contains("dns"));
        assert!(!e.message.contains("secret") && !e.message.contains('?'));
    }

    #[test]
    fn cancelled_message_is_category_and_host_only() {
        let e = EngineError::new(
            Kind::Cancelled,
            Some("example.test"),
            "the request was cancelled",
        );
        assert_eq!(category(&e.kind), "cancelled");
        assert!(e.message.contains("cancelled") && e.message.contains("example.test"));
        assert!(!e.message.contains('?') && !e.message.contains("secret"));
    }

    #[test]
    fn map_connect_refused() {
        let rt = crate::runtime::runtime();
        let client = reqwest::Client::new();
        let err = rt
            .block_on(client.get("http://127.0.0.1:1/").send())
            .unwrap_err();
        assert_eq!(map_reqwest_error(&err, "127.0.0.1").kind, Kind::Connect);
    }
}
