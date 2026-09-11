//! The cancel token (feature 003). `CancellationToken` is the single source of truth; the Python
//! `CancelToken` is a thin wrapper that adds the reason (research 10).

use crate::runtime::runtime;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::future::Future;
use std::task::Poll;
use std::time::{Duration, Instant};
use tokio_util::sync::CancellationToken;

/// How often a blocking wait looks at pending signals (research 7).
pub const TICK: Duration = Duration::from_millis(50);

#[pyclass(frozen, module = "hyperly._native")]
pub struct Token {
    inner: CancellationToken,
}

impl Token {
    pub fn inner(&self) -> &CancellationToken {
        &self.inner
    }
}

/// Blocks for at most `d`; true if the token is (or becomes) cancelled.
fn wait_slice(token: &CancellationToken, d: Duration) -> bool {
    runtime().block_on(async { tokio::time::timeout(d, token.cancelled()).await.is_ok() })
}

/// Waits for cancellation in slices of at most `TICK`. `slice` does the blocking part (with the GIL
/// released, in the Python method); `between` runs after each slice that ended without a result
/// (signal check). `Ok(true)` once cancelled, `Ok(false)` when `timeout` passes first.
fn wait_loop<E>(
    timeout: Option<Duration>,
    mut slice: impl FnMut(Duration) -> bool,
    mut between: impl FnMut() -> Result<(), E>,
) -> Result<bool, E> {
    let end = timeout.map(|t| Instant::now() + t);
    loop {
        let left = match end {
            Some(end) => end.saturating_duration_since(Instant::now()),
            None => TICK,
        };
        if slice(left.min(TICK)) {
            return Ok(true);
        }
        between()?;
        if end.is_some_and(|end| Instant::now() >= end) {
            return Ok(false);
        }
    }
}

#[pymethods]
impl Token {
    #[new]
    fn new() -> Self {
        Token {
            inner: CancellationToken::new(),
        }
    }

    fn cancel(&self) {
        self.inner.cancel();
    }

    fn is_cancelled(&self) -> bool {
        self.inner.is_cancelled()
    }

    /// Blocks until cancelled (true) or `timeout` seconds pass (false). Releases the GIL and
    /// notices Ctrl-C every `TICK`.
    #[pyo3(signature = (timeout=None))]
    fn wait(&self, py: Python<'_>, timeout: Option<f64>) -> PyResult<bool> {
        let timeout = match timeout {
            None => None,
            Some(t) => Some(Duration::try_from_secs_f64(t).map_err(|_| {
                PyValueError::new_err("timeout must be a non-negative number of seconds")
            })?),
        };
        let token = self.inner.clone();
        wait_loop(
            timeout,
            |d| py.detach(|| wait_slice(&token, d)),
            || py.check_signals(),
        )
    }

    /// An awaitable that completes when the token is cancelled. Needs a running event loop.
    fn wait_async<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let token = self.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            token.cancelled().await;
            Ok(())
        })
    }
}

#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the engine uses it from the next phase (T012)")
)]
pub enum Raced<T> {
    Done(T),
    Cancelled,
}

/// Runs `fut` unless the token is cancelled first. The token is polled first, so when both are
/// ready the cancellation wins, and the loser is dropped (research 11).
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the engine uses it from the next phase (T012)")
)]
pub async fn race<F: Future>(token: Option<&CancellationToken>, fut: F) -> Raced<F::Output> {
    let Some(token) = token else {
        return Raced::Done(fut.await);
    };
    let mut cancelled = std::pin::pin!(token.cancelled());
    let mut fut = std::pin::pin!(fut);
    std::future::poll_fn(|cx| {
        if cancelled.as_mut().poll(cx).is_ready() {
            return Poll::Ready(Raced::Cancelled);
        }
        match fut.as_mut().poll(cx) {
            Poll::Ready(v) => Poll::Ready(Raced::Done(v)),
            Poll::Pending => Poll::Pending,
        }
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;

    #[test]
    fn cancel_twice_keeps_it_cancelled() {
        let t = CancellationToken::new();
        assert!(!t.is_cancelled());
        t.cancel();
        t.cancel();
        assert!(t.is_cancelled());
    }

    #[test]
    fn wait_returns_at_once_when_already_cancelled() {
        let t = CancellationToken::new();
        t.cancel();
        let start = Instant::now();
        let r: Result<bool, ()> = wait_loop(None, |d| wait_slice(&t, d), || Ok(()));
        assert_eq!(r, Ok(true));
        assert!(start.elapsed() < Duration::from_millis(20));
    }

    #[test]
    fn wait_times_out_after_the_limit() {
        let t = CancellationToken::new();
        let start = Instant::now();
        let r: Result<bool, ()> = wait_loop(
            Some(Duration::from_millis(120)),
            |d| wait_slice(&t, d),
            || Ok(()),
        );
        assert_eq!(r, Ok(false));
        let took = start.elapsed();
        assert!(took >= Duration::from_millis(120) && took < Duration::from_millis(400));
    }

    #[test]
    fn wait_is_woken_by_cancel_from_another_thread() {
        let t = CancellationToken::new();
        let other = t.clone();
        let handle = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(60));
            other.cancel();
        });
        let start = Instant::now();
        let r: Result<bool, ()> = wait_loop(None, |d| wait_slice(&t, d), || Ok(()));
        handle.join().unwrap();
        assert_eq!(r, Ok(true));
        assert!(start.elapsed() < Duration::from_millis(200));
    }

    #[test]
    fn wait_stops_when_the_between_step_fails() {
        let t = CancellationToken::new();
        let r: Result<bool, &str> = wait_loop(None, |d| wait_slice(&t, d), || Err("interrupted"));
        assert_eq!(r, Err("interrupted"));
    }

    #[test]
    fn race_prefers_the_token_when_both_are_ready() {
        let t = CancellationToken::new();
        t.cancel();
        let polled = Arc::new(AtomicBool::new(false));
        let seen = polled.clone();
        let out = runtime().block_on(race(Some(&t), async move {
            seen.store(true, Ordering::SeqCst);
            1
        }));
        assert!(matches!(out, Raced::Cancelled));
        assert!(!polled.load(Ordering::SeqCst), "the future must not run");
    }

    #[test]
    fn race_drops_the_future_on_cancel() {
        struct Flag(Arc<AtomicBool>);
        impl Drop for Flag {
            fn drop(&mut self) {
                self.0.store(true, Ordering::SeqCst);
            }
        }
        let dropped = Arc::new(AtomicBool::new(false));
        let t = CancellationToken::new();
        let canceller = t.clone();
        let guard = Flag(dropped.clone());
        let out = runtime().block_on(async {
            tokio::spawn(async move {
                tokio::time::sleep(Duration::from_millis(30)).await;
                canceller.cancel();
            });
            race(Some(&t), async move {
                let _guard = guard;
                std::future::pending::<()>().await;
            })
            .await
        });
        assert!(matches!(out, Raced::Cancelled));
        assert!(dropped.load(Ordering::SeqCst));
    }

    #[test]
    fn race_without_a_token_just_runs() {
        let out = runtime().block_on(race(None, async { 7 }));
        assert!(matches!(out, Raced::Done(7)));
    }
}
