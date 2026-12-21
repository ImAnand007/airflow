use std::io;
use std::path::Path;
use std::process::Child;
use std::sync::Mutex;
use std::thread::{self, JoinHandle};
use std::time::Instant;

use crate::limits::{MAX_RECORD_BYTES, SHUTDOWN_GRACE, SHUTDOWN_POLL};
use crate::record::{RecordSink, RecordSource, check_outgoing_record};

type EventCallback = Box<dyn Fn(Vec<u8>) + Send>;
type ExitCallback = Box<dyn Fn(io::Result<()>) + Send>;

pub struct Transport {
    sink: Mutex<Option<Box<dyn RecordSink>>>,
    reader: Mutex<Option<JoinHandle<()>>>,
    process: Mutex<Option<Child>>,
    #[cfg(windows)]
    job: Mutex<Option<crate::job::JobHandle>>,
}

impl Transport {
    /// Starts the bundled interpreter as the core child under `payload`.
    ///
    /// The payload holds `python/` with the interpreter and `core/` with the
    /// runtime. The child runs `python/python.exe -B -s -E -X utf8 -u -m
    /// runtime.server` with `core/` as its working directory, without a console,
    /// and with the Python path variables dropped.
    #[cfg(windows)]
    pub fn launch(
        payload: &Path,
        on_event: impl Fn(Vec<u8>) + Send + 'static,
        on_exit: impl Fn(io::Result<()>) + Send + 'static,
    ) -> io::Result<Self> {
        let started = crate::spawn::start(payload)?;

        let transport = Self::from_channels(started.sink, started.source, on_event, on_exit)?;
        *transport.process.lock().map_err(|_| closed())? = Some(started.process);
        *transport.job.lock().map_err(|_| closed())? = Some(started.job);
        Ok(transport)
    }

    /// Reports that this build has no core transport.
    #[cfg(not(windows))]
    pub fn launch(
        _payload: &Path,
        _on_event: impl Fn(Vec<u8>) + Send + 'static,
        _on_exit: impl Fn(io::Result<()>) + Send + 'static,
    ) -> io::Result<Self> {
        Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "the core transport is Windows only",
        ))
    }

    /// Builds a transport over caller-supplied channels, without a child process.
    pub fn from_channels(
        sink: Box<dyn RecordSink>,
        source: Box<dyn RecordSource>,
        on_event: impl Fn(Vec<u8>) + Send + 'static,
        on_exit: impl Fn(io::Result<()>) + Send + 'static,
    ) -> io::Result<Self> {
        let reader = spawn_reader(source, Box::new(on_event), Box::new(on_exit))?;

        Ok(Self {
            sink: Mutex::new(Some(sink)),
            reader: Mutex::new(Some(reader)),
            process: Mutex::new(None),
            #[cfg(windows)]
            job: Mutex::new(None),
        })
    }

    /// Writes one validated record, which must already end in a newline.
    pub fn send(&self, line: &[u8]) -> io::Result<()> {
        check_outgoing_record(line)?;

        match self.sink.lock().map_err(|_| closed())?.as_ref() {
            Some(sink) => sink.write_record(line),
            None => Err(closed()),
        }
    }

    /// Closes the core's input, reaps the child and joins the reader.
    pub fn shutdown(&self) {
        if let Ok(mut guard) = self.sink.lock() {
            guard.take();
        }

        let child = self.process.lock().ok().and_then(|mut guard| guard.take());
        if let Some(mut child) = child {
            wait_for_exit(&mut child);
            let _ = child.wait();
        }

        #[cfg(windows)]
        if let Ok(mut guard) = self.job.lock() {
            guard.take();
        }

        if let Ok(mut guard) = self.reader.lock()
            && let Some(reader) = guard.take()
        {
            let _ = reader.join();
        }
    }
}

impl Drop for Transport {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn spawn_reader(
    mut source: Box<dyn RecordSource>,
    on_event: EventCallback,
    on_exit: ExitCallback,
) -> io::Result<JoinHandle<()>> {
    thread::Builder::new()
        .name("freefall-core-output".to_string())
        .spawn(move || on_exit(read_records(source.as_mut(), &on_event)))
}

fn read_records(source: &mut dyn RecordSource, on_event: &EventCallback) -> io::Result<()> {
    loop {
        match source.read_record(MAX_RECORD_BYTES) {
            Ok(Some(record)) => on_event(record),
            Ok(None) => return Ok(()),
            Err(error) => return Err(error),
        }
    }
}

fn wait_for_exit(child: &mut Child) {
    let deadline = Instant::now() + SHUTDOWN_GRACE;
    while Instant::now() < deadline {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) => thread::sleep(SHUTDOWN_POLL),
            Err(_) => break,
        }
    }
    let _ = child.kill();
}

fn closed() -> io::Error {
    io::Error::new(io::ErrorKind::BrokenPipe, "the core input is closed")
}
