//! The connect limit. reqwest's own is per client and cannot be changed per request, so a layer
//! around its connector reads the current request's limit from a task-local (research D-1).

use std::future::Future;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};
use std::time::Duration;
use tokio::time::Instant;

pub type BoxError = Box<dyn std::error::Error + Send + Sync>;

/// What one request knows about its connection.
#[derive(Default)]
pub struct Connecting {
    limit: Option<Duration>,
    state: Mutex<(u32, Option<Instant>)>, // connects in progress, when the last one finished
}

impl Connecting {
    pub fn new(limit: Option<Duration>) -> Arc<Self> {
        Arc::new(Connecting {
            limit,
            ..Default::default()
        })
    }

    pub fn in_progress(&self) -> bool {
        self.state.lock().unwrap().0 > 0
    }

    pub fn finished_at(&self) -> Option<Instant> {
        self.state.lock().unwrap().1
    }
}

tokio::task_local! {
    pub static CONNECTING: Arc<Connecting>;
}

#[derive(Debug)]
pub struct ConnectTimedOut;

impl std::fmt::Display for ConnectTimedOut {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("connect timed out")
    }
}

impl std::error::Error for ConnectTimedOut {}

#[derive(Clone)]
pub struct ConnectLimit;

impl<S> tower_layer::Layer<S> for ConnectLimit {
    type Service = Limited<S>;
    fn layer(&self, inner: S) -> Limited<S> {
        Limited(inner)
    }
}

#[derive(Clone)]
pub struct Limited<S>(S);

/// Marks the connect as over even if the request is dropped while connecting.
struct Finish(Arc<Connecting>);

impl Drop for Finish {
    fn drop(&mut self) {
        let mut state = self.0.state.lock().unwrap();
        state.0 -= 1;
        state.1 = Some(Instant::now());
    }
}

impl<S, R> tower_service::Service<R> for Limited<S>
where
    S: tower_service::Service<R, Error = BoxError>,
    S::Future: Send + 'static,
    S::Response: 'static,
{
    type Response = S::Response;
    type Error = BoxError;
    type Future = Pin<Box<dyn Future<Output = Result<S::Response, BoxError>> + Send>>;

    fn poll_ready(&mut self, cx: &mut Context<'_>) -> Poll<Result<(), BoxError>> {
        self.0.poll_ready(cx)
    }

    fn call(&mut self, request: R) -> Self::Future {
        let current = CONNECTING.try_with(Arc::clone).ok();
        if let Some(c) = &current {
            c.state.lock().unwrap().0 += 1;
        }
        let finish = current.clone().map(Finish);
        let connect = self.0.call(request);
        Box::pin(async move {
            let _finish = finish;
            match current.and_then(|c| c.limit) {
                Some(limit) => tokio::time::timeout(limit, connect)
                    .await
                    .map_err(|_| BoxError::from(ConnectTimedOut))?,
                None => connect.await,
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::runtime::runtime;
    use tower_layer::Layer;
    use tower_service::Service;

    struct Slow(Duration);

    impl Service<()> for Slow {
        type Response = ();
        type Error = BoxError;
        type Future = Pin<Box<dyn Future<Output = Result<(), BoxError>> + Send>>;
        fn poll_ready(&mut self, _: &mut Context<'_>) -> Poll<Result<(), BoxError>> {
            Poll::Ready(Ok(()))
        }
        fn call(&mut self, _: ()) -> Self::Future {
            let delay = self.0;
            Box::pin(async move {
                tokio::time::sleep(delay).await;
                Ok(())
            })
        }
    }

    fn connect(delay_ms: u64, limit_ms: u64) -> (Result<(), BoxError>, Arc<Connecting>) {
        let phase = Connecting::new(Some(Duration::from_millis(limit_ms)));
        let mut service = ConnectLimit.layer(Slow(Duration::from_millis(delay_ms)));
        let result = runtime()
            .block_on(CONNECTING.scope(phase.clone(), async move { service.call(()).await }));
        (result, phase)
    }

    #[test]
    fn limits_a_slow_connect_and_records_it() {
        let (ok, phase) = connect(1, 500);
        assert!(ok.is_ok() && !phase.in_progress() && phase.finished_at().is_some());
        let (late, phase) = connect(2000, 20);
        assert!(late.unwrap_err().is::<ConnectTimedOut>() && !phase.in_progress());
    }
}
