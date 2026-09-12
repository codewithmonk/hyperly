//! A request body that records how far the connection has taken it, for the send limit.

use bytes::{Buf, Bytes};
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

/// How far the connection has taken the body, and what is left of it. The remainder is shared
/// so that the request can empty it when it ends: a connection that is slow to close (a stalled
/// upload) then keeps its socket but not the data (FR-015a).
#[derive(Clone, Default)]
pub struct Progress {
    sending: Arc<Mutex<Sending>>,
    rest: Arc<Mutex<Bytes>>,
}

impl Progress {
    pub fn get(&self) -> Sending {
        *self.sending.lock().unwrap()
    }

    /// Empties what has not been sent; the connection sees the end of the body.
    pub fn release(&self) {
        *self.rest.lock().unwrap() = Bytes::new();
    }
}

pub struct Tracked {
    progress: Progress,
}

impl Tracked {
    pub fn new(body: impl Into<Bytes>) -> (Self, Progress) {
        let progress = Progress {
            sending: Arc::default(),
            rest: Arc::new(Mutex::new(body.into())),
        };
        (
            Tracked {
                progress: progress.clone(),
            },
            progress,
        )
    }
}

impl http_body::Body for Tracked {
    type Data = Bytes;
    type Error = Infallible;

    fn poll_frame(
        self: Pin<&mut Self>,
        _: &mut Context<'_>,
    ) -> Poll<Option<Result<http_body::Frame<Bytes>, Infallible>>> {
        let mut rest = self.progress.rest.lock().unwrap();
        if rest.is_empty() {
            return Poll::Ready(None);
        }
        let length = rest.len().min(PIECE);
        // Copied, not sliced: a slice would keep the whole caller's buffer alive for as long as
        // the connection holds it, which defeats `release`.
        let piece = Bytes::copy_from_slice(&rest[..length]);
        rest.advance(length);
        let now = Instant::now();
        let mut sending = self.progress.sending.lock().unwrap();
        sending.last_pull = Some(now);
        if rest.is_empty() {
            sending.done = Some(now);
        }
        Poll::Ready(Some(Ok(http_body::Frame::data(piece))))
    }

    fn is_end_stream(&self) -> bool {
        self.progress.rest.lock().unwrap().is_empty()
    }

    fn size_hint(&self) -> http_body::SizeHint {
        http_body::SizeHint::with_exact(self.progress.rest.lock().unwrap().len() as u64)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use http_body::Body;

    #[test]
    fn releasing_empties_what_the_connection_has_not_taken() {
        let (mut body, progress) = Tracked::new(vec![0; PIECE * 3]);
        let mut cx = Context::from_waker(std::task::Waker::noop());
        assert!(Pin::new(&mut body).poll_frame(&mut cx).is_ready()); // one piece taken
        progress.release();
        assert!(body.is_end_stream());
        assert_eq!(body.size_hint().exact(), Some(0));
        let frame = Pin::new(&mut body).poll_frame(&mut cx);
        assert!(matches!(frame, Poll::Ready(None)));
    }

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
