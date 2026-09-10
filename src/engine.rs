use crate::error::{EngineError, Kind};
use crate::exchange::{build_client, latin1, read_all, send, SendSpec};
use crate::runtime::{runtime, same_process};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::sync::Mutex;

type Headers = Vec<(String, Vec<u8>)>;

#[pyclass(frozen)]
pub struct Engine {
    client: Mutex<Option<reqwest::Client>>,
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
    host: String,
    response: Mutex<Option<reqwest::Response>>,
}

impl ResponseHandle {
    fn new(response: reqwest::Response, host: String) -> Self {
        ResponseHandle {
            status: response.status().as_u16(),
            headers: response
                .headers()
                .iter()
                .map(|(k, v)| (k.as_str().to_owned(), latin1(v.as_bytes())))
                .collect(),
            url: response.url().to_string(),
            host,
            response: Mutex::new(Some(response)),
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
        let body = py.detach(|| runtime().block_on(read_all(response, &self.host, max_size)));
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
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let body = read_all(response, &host, max_size).await;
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
    fn client(&self) -> Result<reqwest::Client, EngineError> {
        if !same_process() {
            return Err(EngineError::new(
                Kind::Closed,
                None,
                "client used after fork",
            ));
        }
        self.client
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
        let c = build_client().map_err(|_| {
            pyo3::exceptions::PyRuntimeError::new_err("could not build the HTTP client")
        })?;
        Ok(Engine {
            client: Mutex::new(Some(c)),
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
        timeout: Option<f64>,
    ) -> PyResult<ResponseHandle> {
        let client = self.client().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body,
            timeout,
        };
        py.detach(|| runtime().block_on(send(&client, spec)))
            .map(|(r, host)| ResponseHandle::new(r, host))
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
        timeout: Option<f64>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let client = self.client().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body,
            timeout,
        };
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            send(&client, spec)
                .await
                .map(|(r, host)| ResponseHandle::new(r, host))
                .map_err(|e| Python::attach(|py| e.into_pyerr(py)))
        })
    }

    fn close(&self) {
        self.client.lock().unwrap().take();
    }
}
