//! A request body that records how far the connection has taken it, for the send limit.

use bytes::Bytes;
use std::convert::Infallible;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};
use tokio::time::Instant;

const PIECE: usize = 64 * 1024;

#[derive(Default, Clone, Copy)]
pub struct Sending {
    /// When the connection last asked for data; `None` until it first does.
    pub last_pull: Option<Instant>,
    /// When the last piece was handed over.
    pub done: Option<Instant>,
}

#[derive(Clone, Default)]
pub struct Progress(Arc<Mutex<Sending>>);

impl Progress {
    pub fn get(&self) -> Sending {
        *self.0.lock().unwrap()
    }
}

pub struct Tracked {
    rest: Bytes,
    progress: Progress,
}

impl Tracked {
    pub fn new(body: impl Into<Bytes>) -> (Self, Progress) {
        let progress = Progress::default();
        let tracked = Tracked {
            rest: body.into(),
            progress: progress.clone(),
        };
        (tracked, progress)
    }
}

impl http_body::Body for Tracked {
    type Data = Bytes;
    type Error = Infallible;

    fn poll_frame(
        mut self: Pin<&mut Self>,
        _: &mut Context<'_>,
    ) -> Poll<Option<Result<http_body::Frame<Bytes>, Infallible>>> {
        if self.rest.is_empty() {
            return Poll::Ready(None);
        }
        let length = self.rest.len().min(PIECE);
        let piece = self.rest.split_to(length);
        let now = Instant::now();
        let mut sending = self.progress.0.lock().unwrap();
        sending.last_pull = Some(now);
        if self.rest.is_empty() {
            sending.done = Some(now);
        }
        drop(sending);
        Poll::Ready(Some(Ok(http_body::Frame::data(piece))))
    }

    fn is_end_stream(&self) -> bool {
        self.rest.is_empty()
    }

    fn size_hint(&self) -> http_body::SizeHint {
        http_body::SizeHint::with_exact(self.rest.len() as u64)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use http_body::Body;

    #[test]
    fn exact_size_and_progress() {
        let (mut body, progress) = Tracked::new(vec![0; PIECE + 1]);
        assert_eq!(body.size_hint().exact(), Some(PIECE as u64 + 1));
        assert!(progress.get().last_pull.is_none());
        let mut cx = Context::from_waker(std::task::Waker::noop());
        assert!(Pin::new(&mut body).poll_frame(&mut cx).is_ready());
        assert!(progress.get().last_pull.is_some() && progress.get().done.is_none());
        assert!(Pin::new(&mut body).poll_frame(&mut cx).is_ready());
        assert!(progress.get().done.is_some() && body.is_end_stream());
    }
}
