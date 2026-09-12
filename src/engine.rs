use crate::cancel::{race, Raced, Token, TICK};
use crate::error::{map_body_error, EngineError, Kind};
use crate::exchange::{
    pairs, read_all, read_chunk, reason, send, Clients, Limits, Pool, SendSpec, Sent,
};
use crate::redirect::Policy;
use crate::runtime::{runtime, same_process};
use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::pybacked::PyBackedBytes;
use pyo3::types::PyBytes;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::SeqCst};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::sync::Semaphore;
use tokio::time::Instant;
use tokio_util::sync::CancellationToken;

type Headers = Vec<(String, Vec<u8>)>;

/// The caller's `bytes` as the request body: held, not copied, so a large upload does not
/// stall the event loop while it is handed over.
fn shared(body: Option<PyBackedBytes>) -> Option<bytes::Bytes> {
    body.map(bytes::Bytes::from_owner)
}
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

/// Builds `bytes` without holding the interpreter lock during a large copy, which would
/// stall the caller's event loop for as long as the copy takes (tens of ms for 32 MiB).
fn to_bytes<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    if data.len() < 256 * 1024 {
        return Ok(PyBytes::new(py, data));
    }
    // SAFETY: a null source gives an uninitialised bytes object of this length. Nothing else can
    // see it until it is returned, and every byte is written first.
    unsafe {
        let object =
            ffi::PyBytes_FromStringAndSize(std::ptr::null(), data.len() as ffi::Py_ssize_t);
        let object = Bound::from_owned_ptr_or_err(py, object)?;
        let target = ffi::PyBytes_AsString(object.as_ptr()) as usize;
        py.detach(|| {
            std::ptr::copy_nonoverlapping(data.as_ptr(), target as *mut u8, data.len());
        });
        Ok(object.cast_into_unchecked())
    }
}

#[pyclass(frozen)]
pub struct Engine {
    clients: Mutex<Option<Arc<Clients>>>,
    /// One permit per request in progress; closed with the client.
    slots: Arc<Semaphore>,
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
    stream: Arc<Stream>,
    /// The token the call was made with; reads are raced against it (research 11).
    token: Option<CancellationToken>,
}

type Unread = (reqwest::Response, tokio::sync::OwnedSemaphorePermit);

/// The unread body. Shared with the future of an async read, which outlives the call.
struct Stream {
    body: Mutex<Option<Unread>>,
    closed: AtomicBool,
    read: AtomicU64,
    /// An error met while filling a batch, delivered on the next read.
    failed: Mutex<Option<EngineError>>,
    /// The token fired while the body was unread or being read: the body is gone (data-model
    /// "Stream states"). Set only when something was dropped, so a stream that had ended is not touched.
    cancelled: AtomicBool,
    /// Fires when the stream is closed or dropped, so its watcher task ends with it.
    done: CancellationToken,
}

impl Drop for Stream {
    fn drop(&mut self) {
        self.done.cancel();
    }
}

fn cancelled(host: &str) -> EngineError {
    EngineError::new(Kind::Cancelled, Some(host), "cancelled")
}

/// Drops the unread body, and with it the connection and the slot, the moment the token fires,
/// even if nobody is reading (US6 scenario 3). Ends with the stream.
fn watch(token: CancellationToken, stream: &Arc<Stream>) {
    let (stream, done) = (Arc::downgrade(stream), stream.done.clone());
    runtime().spawn(async move {
        if let Raced::Cancelled = race(Some(&token), done.cancelled()).await {
            if let Some(stream) = stream.upgrade() {
                // The flag is set under the lock a reader takes the body under, so a reader
                // never finds the body gone without the flag (it would call that misuse).
                let mut body = stream.body.lock().unwrap();
                if body.take().is_some() {
                    stream.cancelled.store(true, SeqCst);
                }
            }
        }
    });
}

impl ResponseHandle {
    fn new(sent: Sent, token: Option<CancellationToken>) -> Self {
        let status = sent.response.status().as_u16();
        // These never have a body: reading would only trip the decompressor over nothing.
        let bodiless = sent.final_method == "HEAD" || matches!(status, 204 | 205 | 304);
        let (headers, url, reason) = (
            pairs(sent.response.headers()),
            sent.response.url().to_string(),
            reason(&sent.response),
        );
        let stream = Arc::new(Stream {
            body: Mutex::new(Some((sent.response, sent.slot))),
            closed: AtomicBool::new(false),
            read: AtomicU64::new(0),
            failed: Mutex::new(None),
            cancelled: AtomicBool::new(false),
            done: CancellationToken::new(),
        });
        if let Some(token) = &token {
            watch(token.clone(), &stream);
        }
        ResponseHandle {
            status,
            headers,
            url,
            reason,
            method: sent.method,
            request_url: sent.url,
            sent_headers: sent.headers,
            history: sent.history,
            host: sent.host,
            bodiless,
            receive: sent.receive,
            deadline: sent.deadline,
            stream,
            token,
        }
    }

    fn next(&self) -> Result<Option<Unread>, EngineError> {
        if self.bodiless {
            self.stream.body.lock().unwrap().take(); // nothing to read: free the slot
            return Ok(None);
        }
        if let Some(e) = self.stream.failed.lock().unwrap().take() {
            return Err(e);
        }
        let taken = self.stream.body.lock().unwrap().take();
        if taken.is_none() && self.stream.cancelled.load(SeqCst) {
            return Err(cancelled(&self.host));
        }
        Ok(taken)
    }

    fn take(&self) -> Result<Unread, EngineError> {
        self.stream.body.lock().unwrap().take().ok_or_else(|| {
            if self.stream.cancelled.load(SeqCst) {
                return cancelled(&self.host);
            }
            EngineError::new(
                Kind::Misuse,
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
        let (response, slot) = self.take().map_err(|e| e.into_pyerr(py))?;
        let (bodiless, receive, deadline) = (self.bodiless, self.receive, self.deadline);
        let (host, token, stream) = (
            self.host.clone(),
            self.token.clone(),
            Arc::clone(&self.stream),
        );
        let body = wait_interruptibly(py, async move {
            let _slot = slot;
            if bodiless {
                return Ok(Vec::new());
            }
            read_all_unless_cancelled(&stream, token, response, &host, max_size, receive, deadline)
                .await
        })?;
        match body {
            Ok(b) => to_bytes(py, &b),
            Err(e) => Err(e.into_pyerr(py)),
        }
    }

    fn read_all_async<'py>(
        &self,
        py: Python<'py>,
        max_size: Option<u64>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let (response, slot) = self.take().map_err(|e| e.into_pyerr(py))?;
        let host = self.host.clone();
        let (bodiless, receive, deadline) = (self.bodiless, self.receive, self.deadline);
        let (token, stream) = (self.token.clone(), Arc::clone(&self.stream));
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let _slot = slot;
            let body = if bodiless {
                Ok(Vec::new())
            } else {
                read_all_unless_cancelled(
                    &stream, token, response, &host, max_size, receive, deadline,
                )
                .await
            };
            Python::attach(|py| match body {
                Ok(b) => to_bytes(py, &b).map(Bound::unbind),
                Err(e) => Err(e.into_pyerr(py)),
            })
        })
    }

    /// The next piece, or `None` at the end. `max_total` bounds all pieces together.
    fn read_chunk<'py>(
        &self,
        py: Python<'py>,
        max_total: Option<u64>,
    ) -> PyResult<Option<Bound<'py, PyBytes>>> {
        let Some(response) = self.next().map_err(|e| e.into_pyerr(py))? else {
            return Ok(None);
        };
        let (stream, receive, deadline) = (Arc::clone(&self.stream), self.receive, self.deadline);
        let (host, token) = (self.host.clone(), self.token.clone());
        let piece = wait_interruptibly(py, async move {
            piece_unless_cancelled(
                &stream, token, response, &host, max_total, receive, deadline,
            )
            .await
        })?;
        piece
            .map(|p| p.map(|b| PyBytes::new(py, &b)))
            .map_err(|e| e.into_pyerr(py))
    }

    fn read_chunk_async<'py>(
        &self,
        py: Python<'py>,
        max_total: Option<u64>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let response = self.next().map_err(|e| e.into_pyerr(py))?;
        let (stream, receive, deadline) = (Arc::clone(&self.stream), self.receive, self.deadline);
        let (host, token) = (self.host.clone(), self.token.clone());
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let result = match response {
                Some(r) => {
                    piece_unless_cancelled(&stream, token, r, &host, max_total, receive, deadline)
                        .await
                }
                None => Ok(None),
            };
            Python::attach(|py| {
                result
                    .map(|p| p.map(|b| PyBytes::new(py, &b).unbind()))
                    .map_err(|e| e.into_pyerr(py))
            })
        })
    }

    fn close(&self) {
        self.stream.done.cancel();
        self.stream.closed.store(true, SeqCst);
        self.stream.body.lock().unwrap().take();
    }
}

async fn read_all_unless_cancelled(
    stream: &Stream,
    token: Option<CancellationToken>,
    response: reqwest::Response,
    host: &str,
    max_size: Option<u64>,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) -> Result<Vec<u8>, EngineError> {
    match race(
        token.as_ref(),
        read_all(response, host, max_size, receive, deadline),
    )
    .await
    {
        Raced::Done(body) => body,
        Raced::Cancelled => {
            stream.cancelled.store(true, SeqCst);
            Err(cancelled(host))
        }
    }
}

async fn piece_unless_cancelled(
    stream: &Stream,
    token: Option<CancellationToken>,
    unread: Unread,
    host: &str,
    max_total: Option<u64>,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) -> Result<Option<bytes::Bytes>, EngineError> {
    match race(
        token.as_ref(),
        piece(stream, unread, host, max_total, receive, deadline),
    )
    .await
    {
        Raced::Done(piece) => piece,
        Raced::Cancelled => {
            stream.cancelled.store(true, SeqCst);
            Err(cancelled(host))
        }
    }
}

/// Decompressors hand out 4 KiB at a time; without batching, each would cost a call from Python.
const BATCH: usize = 64 * 1024;

/// One read; the response goes back unless it ended, failed, or was closed meanwhile.
async fn piece(
    stream: &Stream,
    (mut response, slot): Unread,
    host: &str,
    max_total: Option<u64>,
    receive: Option<Duration>,
    deadline: Option<Instant>,
) -> Result<Option<bytes::Bytes>, EngineError> {
    let Some(first) = read_chunk(&mut response, host, receive, deadline).await? else {
        return Ok(None);
    };
    let mut ended = false;
    let chunk = if first.len() >= BATCH {
        first
    } else {
        let mut batch = first.to_vec();
        // Add only what is ready now: a zero timeout polls once and never waits.
        while batch.len() < BATCH && !ended {
            match tokio::time::timeout(Duration::ZERO, response.chunk()).await {
                Err(_) => break,
                Ok(Ok(Some(more))) => batch.extend_from_slice(&more),
                Ok(Ok(None)) => ended = true,
                Ok(Err(e)) => {
                    *stream.failed.lock().unwrap() = Some(map_body_error(&e, host));
                    ended = true;
                }
            }
        }
        batch.into()
    };
    let length = chunk.len() as u64;
    let total = stream.read.fetch_add(length, SeqCst) + length;
    if max_total.is_some_and(|max| total > max) {
        return Err(EngineError::new(
            Kind::TooLarge,
            Some(host),
            "body exceeds max_body_size",
        ));
    }
    let mut unread = stream.body.lock().unwrap();
    if !ended && !stream.closed.load(SeqCst) {
        *unread = Some((response, slot));
    }
    Ok(Some(chunk))
}

impl Engine {
    fn clients(&self) -> Result<Arc<Clients>, EngineError> {
        if !same_process() {
            return Err(EngineError::new(
                Kind::Misuse,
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

/// The send, ended at once if the token is cancelled. Dropping the losing future abandons every
/// wait inside it (slot, connect, hops, headers) and frees the slot (FR-008).
async fn send_unless_cancelled(
    clients: Arc<Clients>,
    slots: Arc<Semaphore>,
    spec: SendSpec,
    token: Option<CancellationToken>,
) -> Result<Sent, EngineError> {
    match race(token.as_ref(), send(&clients, slots, spec)).await {
        Raced::Done(sent) => sent,
        Raced::Cancelled => Err(EngineError::new(Kind::Cancelled, None, "cancelled")),
    }
}

/// Blocks with the GIL released, waking every `TICK` to look at pending signals (research 7).
/// `check_signals` only does anything on the main thread, so other threads just keep waiting.
/// Ctrl-C (or a handler that raises) abandons the work.
fn wait_interruptibly<T: Send + 'static>(
    py: Python<'_>,
    work: impl std::future::Future<Output = T> + Send + 'static,
) -> PyResult<T> {
    let mut task = runtime().spawn(work);
    loop {
        match py
            .detach(|| runtime().block_on(async { tokio::time::timeout(TICK, &mut task).await }))
        {
            Ok(joined) => {
                return joined.map_err(|_| {
                    pyo3::exceptions::PyRuntimeError::new_err("the engine task failed")
                })
            }
            Err(_) => {
                if let Err(e) = py.check_signals() {
                    task.abort();
                    return Err(e);
                }
            }
        }
    }
}

#[pymethods]
impl Engine {
    // the private engine contract passes primitives positionally
    #![allow(clippy::too_many_arguments)]

    #[new]
    fn new(max_requests: usize, max_idle_per_host: usize, idle_timeout: Option<f64>) -> Self {
        let pool = Pool {
            max_idle_per_host,
            idle_timeout: idle_timeout.and_then(|s| Duration::try_from_secs_f64(s).ok()),
        };
        Engine {
            clients: Mutex::new(Some(Arc::new(Clients::new(pool)))),
            slots: Arc::new(Semaphore::new(max_requests)),
        }
    }

    fn send_blocking(
        &self,
        py: Python<'_>,
        method: String,
        url: String,
        headers: Headers,
        scoped_headers: Headers,
        scope_url: Option<String>,
        body: Option<PyBackedBytes>,
        limits: Limits,
        redirects: Redirects,
        token: Option<PyRef<'_, Token>>,
    ) -> PyResult<ResponseHandle> {
        let clients = self.clients().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body: shared(body),
            limits,
            redirects: policy(redirects),
        };
        let slots = Arc::clone(&self.slots);
        let token = token.map(|t| t.inner().clone());
        let for_handle = token.clone();
        wait_interruptibly(py, send_unless_cancelled(clients, slots, spec, token))?
            .map(|sent| ResponseHandle::new(sent, for_handle))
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
        body: Option<PyBackedBytes>,
        limits: Limits,
        redirects: Redirects,
        token: Option<PyRef<'py, Token>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let clients = self.clients().map_err(|e| e.into_pyerr(py))?;
        let spec = SendSpec {
            method,
            url,
            headers,
            scoped_headers,
            scope_url,
            body: shared(body),
            limits,
            redirects: policy(redirects),
        };
        let slots = Arc::clone(&self.slots);
        let token = token.map(|t| t.inner().clone());
        let for_handle = token.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            send_unless_cancelled(clients, slots, spec, token)
                .await
                .map(|sent| ResponseHandle::new(sent, for_handle))
                .map_err(|e| Python::attach(|py| e.into_pyerr(py)))
        })
    }

    fn close(&self) {
        self.clients.lock().unwrap().take();
        self.slots.close(); // waiting requests fail at once; running ones keep their permits
    }
}
