//! The Windows transport that runs the Freefall core for the Tauri client.
//!
//! The core is one child process speaking one JSON object per line over its
//! standard input and output. This crate starts the bundled interpreter from a
//! payload and moves raw bytes in both directions; the wire layer validates the
//! records.

#[cfg(windows)]
mod job;
mod limits;
mod record;
#[cfg(windows)]
mod spawn;
mod transport;

pub use record::{RecordSink, RecordSource};
pub use transport::Transport;
