use crate::error::{EngineError, Kind};
use crate::exchange::{
    build_clients, pairs, read_all, reason, send, Clients, Limits, SendSpec, Sent,
};
use crate::redirect::Policy;
use crate::runtime::{runtime, same_process};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::sync::Mutex;
use std::time::Duration;
use tokio::time::Instant;

type Headers = Vec<(String, Vec<u8>)>;
/// (follow, maximum, allow https to http, allow cross-origin credentials, sensitive names)
type Redirects = (bool, u32, bool, bool, Vec<String>);

fn policy(r: Redirects) -> Policy {
    Policy {
        follow: r.0,
        max: r.1,
        allow_downgrade: r.2,
        allow_cross_origin_auth: r.3,
        sensitive: r.4,
    }
}

#[pyclass(frozen)]
pub struct Engine {
    clients: Mutex<Option<Clients>>,
}

/// A received response head; the body stays on the wire until read or closed.
#[pyclass(frozen)]
pub struct ResponseHandle {
    #[pyo3(get)]
    status: u16,
    #[pyo3(get)]
    headers: Vec<(String, String)>,
    #[pyo3(get)]
    url: String,
    #[pyo3(get)]
    reason: String,
    #[pyo3(get)]
    method: String,
    #[pyo3(get)]
    request_url: String,
    #[pyo3(get)]
    sent_headers: Vec<(String, String)>,
    #[pyo3(get)]
    history: Vec<(u16, String, String)>,
    host: String,
    bodiless: bool,
    receive: Option<Duration>,
    deadline: Option<Instant>,
    response: Mutex<Option<reqwest::Response>>,
}

impl ResponseHandle {
    fn new(sent: Sent) -> Self {
        let status = sent.response.status().as_u16();
        // These never have a body: reading would only trip the decompressor over nothing.
        let bodiless = sent.final_method == "HEAD" || matches!(status, 204 | 205 | 304);
        ResponseHandle {
            status,
            headers: pairs(sent.response.headers()),
            url: sent.response.url().to_string(),
            reason: reason(&sent.response),
            method: sent.method,
            request_url: sent.url,
            sent_headers: sent.headers,
            history: sent.history,
            host: sent.host,
            bodiless,
            receive: sent.receive,
            deadline: sent.deadline,
            response: Mutex::new(Some(sent.response)),
        }
    }

    fn take(&self) -> Result<reqwest::Response, EngineError> {
        self.response.lock().unwrap().take().ok_or_else(|| {
            EngineError::new(
                Kind::Closed,
                Some(&self.host),
                "response body already consumed",
            )
        })
    }
}

#[pymethods]
impl ResponseHandle {
    fn read_all<'py>(
        &self,
        py: Python<'py>,
        max_size: Option<u64>,
    ) -> PyResult<Bound<'py, PyBytes>> {
        let response = self.take().map_err(|e| e.into_pyerr(py))?;
        let (bodiless, receive, deadline) = (self.bodiless, self.receive, self.deadline);
        let body = py.detach(|| {
            if bodiless {
                return Ok(Vec::new());
            }
            runtime().block_on(read_all(response, &self.host, max_size, receive, deadline))
        });
        body.map(|b| PyBytes::new(py, &b))
            .map_err(|e| e.into_pyerr(py))
    }

    fn read_all_async<'py>(
        &self,
        py: Python<'py>,
        max_size: Option<u64>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let response = self.take().map_err(|e| e.into_pyerr(py))?;
        let host = self.host.clone();
        let (bodiless, receive, deadline) = (self.bodiless, self.receive, self.deadline);
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let body = if bodiless {
                Ok(Vec::new())
            } else {
                read_all(response, &host, max_size, receive, deadline).await
            };
            Python::attach(|py| {
                body.map(|b| PyBytes::new(py, &b).unbind())
                    .map_err(|e| e.into_pyerr(py))
            })
        })
    }

    fn close(&self) {
        self.response.lock().unwrap().take();
    }
}

impl Engine {
    fn clients(&self) -> Result<Clients, EngineError> {
        if !same_process() {
            return Err(EngineError::new(
                Kind::Closed,
                None,
                "client used after fork",
            ));
        }
        self.clients
            .lock()
            .unwrap()
            .clone()
            .ok_or_else(|| EngineError::new(Kind::Closed, None, "client is closed"))
    }
}

#[pymethods]
impl Engine {
    // the private engine contract passes primitives positionally
    #![allow(clippy::too_many_arguments)]

    #[new]
    fn new() -> PyResult<Self> {
        let c = build_clients().map_err(|_| {
            pyo3::exceptions::PyRuntimeError::new_err("could not build the HTTP client")
        })?;
        Ok(Engine {
            clients: Mutex::new(Some(c)),
        })
    }

    fn send_blocking(
        &self,
        py: Python<'_>,
        method: String,
        url: String,
        headers: Headers,
        scoped_headers: Headers,
        scope_url: Option<String>,
        body: Option<Vec<u8>>,
        limits: Limits,
        redirects: Redirects,
    ) -> PyResult<ResponseHandle> {
        let clients = self.clients().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body,
            limits,
            redirects: policy(redirects),
        };
        py.detach(|| runtime().block_on(send(&clients, spec)))
            .map(ResponseHandle::new)
            .map_err(|e| e.into_pyerr(py))
    }

    fn send_async<'py>(
        &self,
        py: Python<'py>,
        method: String,
        url: String,
        headers: Headers,
        scoped_headers: Headers,
        scope_url: Option<String>,
        body: Option<Vec<u8>>,
        limits: Limits,
        redirects: Redirects,
    ) -> PyResult<Bound<'py, PyAny>> {
        let clients = self.clients().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body,
            limits,
            redirects: policy(redirects),
        };
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            send(&clients, spec)
                .await
                .map(ResponseHandle::new)
                .map_err(|e| Python::attach(|py| e.into_pyerr(py)))
        })
    }

    fn close(&self) {
        self.clients.lock().unwrap().take();
    }
}
