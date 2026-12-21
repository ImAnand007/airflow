use std::time::Duration;

/// Largest record the protocol permits, in bytes, without its trailing newline.
pub(crate) const MAX_RECORD_BYTES: usize = 1 << 20;

/// Time shutdown waits for a graceful child exit before it terminates the child.
pub(crate) const SHUTDOWN_GRACE: Duration = Duration::from_secs(2);

/// Interval between exit checks while shutdown waits.
pub(crate) const SHUTDOWN_POLL: Duration = Duration::from_millis(20);
