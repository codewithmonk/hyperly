use crate::error::{EngineError, Kind};
use crate::fetch::{build_client, fetch, Fetched};
use crate::runtime::{runtime, same_process};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::sync::Mutex;

type Reply = (u16, Vec<(String, String)>, Py<PyBytes>);

fn to_reply(py: Python<'_>, f: Fetched) -> Reply {
    (f.status, f.headers, PyBytes::new(py, &f.body).unbind())
}

#[pyclass(frozen)]
pub struct Engine {
    client: Mutex<Option<reqwest::Client>>,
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
    #[new]
    fn new() -> PyResult<Self> {
        let c = build_client().map_err(|_| {
            pyo3::exceptions::PyRuntimeError::new_err("could not build the HTTP client")
        })?;
        Ok(Engine {
            client: Mutex::new(Some(c)),
        })
    }

    fn get_blocking(
        &self,
        py: Python<'_>,
        url: String,
        timeout: f64,
        max_body_size: u64,
    ) -> PyResult<Reply> {
        let client = self.client().map_err(|e| e.into_pyerr(py))?;
        let r = py.detach(|| runtime().block_on(fetch(&client, &url, timeout, max_body_size)));
        r.map(|f| to_reply(py, f)).map_err(|e| e.into_pyerr(py))
    }

    fn get_async<'py>(
        &self,
        py: Python<'py>,
        url: String,
        timeout: f64,
        max_body_size: u64,
    ) -> PyResult<Bound<'py, PyAny>> {
        let client = self.client().map_err(|e| e.into_pyerr(py))?;
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let r = fetch(&client, &url, timeout, max_body_size).await;
            Python::attach(|py| r.map(|f| to_reply(py, f)).map_err(|e| e.into_pyerr(py)))
        })
    }

    fn close(&self) {
        self.client.lock().unwrap().take();
    }
}
