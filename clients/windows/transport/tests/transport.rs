use std::io;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use freefall_transport::{RecordSink, RecordSource, Transport};

const WAIT: Duration = Duration::from_secs(5);

type Written = Arc<Mutex<Vec<Vec<u8>>>>;

struct FakeSink {
    written: Written,
}

impl FakeSink {
    fn new() -> (Self, Written) {
        let written = Arc::new(Mutex::new(Vec::new()));
        (
            Self {
                written: Arc::clone(&written),
            },
            written,
        )
    }
}

impl RecordSink for FakeSink {
    fn write_record(&self, line: &[u8]) -> io::Result<()> {
        self.written.lock().unwrap().push(line.to_vec());
        Ok(())
    }
}

struct FakeSource {
    records: Vec<Vec<u8>>,
    failure: Option<&'static str>,
    index: usize,
}

impl FakeSource {
    fn yielding(records: &[&[u8]]) -> Self {
        Self {
            records: records.iter().map(|record| record.to_vec()).collect(),
            failure: None,
            index: 0,
        }
    }

    fn quiet() -> Self {
        Self {
            records: Vec::new(),
            failure: None,
            index: 0,
        }
    }

    fn failing() -> Self {
        Self {
            records: Vec::new(),
            failure: Some("the fake source failed"),
            index: 0,
        }
    }
}

impl RecordSource for FakeSource {
    fn read_record(&mut self, _limit: usize) -> io::Result<Option<Vec<u8>>> {
        if let Some(reason) = self.failure {
            return Err(io::Error::new(io::ErrorKind::InvalidData, reason));
        }

        match self.records.get(self.index) {
            Some(record) => {
                let record = record.clone();
                self.index += 1;
                Ok(Some(record))
            }
            None => Ok(None),
        }
    }
}

fn sink() -> (Box<dyn RecordSink>, Written) {
    let (sink, written) = FakeSink::new();
    (Box::new(sink), written)
}

fn transport_with_sink(sink: Box<dyn RecordSink>) -> Transport {
    Transport::from_channels(sink, Box::new(FakeSource::quiet()), |_| {}, |_| {})
        .expect("spawns the reader")
}

#[test]
fn delivers_each_record_to_the_callback_in_order() {
    let events = Arc::new(Mutex::new(Vec::new()));
    let (sender, receiver) = channel();
    let collected = Arc::clone(&events);
    let (sink, _written) = sink();

    let transport = Transport::from_channels(
        sink,
        Box::new(FakeSource::yielding(&[b"one", b"two"])),
        move |record| collected.lock().unwrap().push(record),
        move |_outcome| {
            let _ = sender.send(());
        },
    )
    .expect("spawns the reader");

    receiver.recv_timeout(WAIT).expect("the reader ends");
    assert_eq!(
        *events.lock().unwrap(),
        vec![b"one".to_vec(), b"two".to_vec()]
    );
    drop(transport);
}

#[test]
fn calls_exit_once_when_the_source_ends() {
    let calls = Arc::new(AtomicUsize::new(0));
    let (sender, receiver) = channel();
    let counted = Arc::clone(&calls);
    let (sink, _written) = sink();

    let transport = Transport::from_channels(
        sink,
        Box::new(FakeSource::yielding(&[b"only"])),
        |_| {},
        move |_outcome| {
            counted.fetch_add(1, Ordering::SeqCst);
            let _ = sender.send(());
        },
    )
    .expect("spawns the reader");

    receiver.recv_timeout(WAIT).expect("the reader ends");
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    drop(transport);
}

#[test]
fn reports_a_clean_end_when_the_source_ends() {
    let (sender, receiver) = channel();
    let (sink, _written) = sink();

    let transport = Transport::from_channels(
        sink,
        Box::new(FakeSource::yielding(&[b"only"])),
        |_| {},
        move |outcome| {
            let _ = sender.send(outcome.is_ok());
        },
    )
    .expect("spawns the reader");

    assert!(receiver.recv_timeout(WAIT).expect("the reader ends"));
    drop(transport);
}

#[test]
fn reports_the_read_failure_to_the_exit_callback() {
    let (sender, receiver) = channel();
    let (sink, _written) = sink();

    let transport = Transport::from_channels(
        sink,
        Box::new(FakeSource::failing()),
        |_| {},
        move |outcome| {
            let _ = sender.send(outcome.map_err(|error| error.kind()));
        },
    )
    .expect("spawns the reader");

    let outcome = receiver.recv_timeout(WAIT).expect("the reader ends");

    assert_eq!(outcome, Err(io::ErrorKind::InvalidData));
    drop(transport);
}

#[test]
fn shutdown_waits_for_the_reader_to_finish() {
    let (sender, receiver) = channel();
    let (sink, _written) = sink();

    let transport = Transport::from_channels(
        sink,
        Box::new(FakeSource::yielding(&[b"one"])),
        |_| {},
        move |_outcome| {
            let _ = sender.send(());
        },
    )
    .expect("spawns the reader");

    transport.shutdown();

    receiver
        .recv_timeout(WAIT)
        .expect("the reader finished before shutdown returned");
}

#[test]
fn send_writes_one_terminated_record() {
    let (sink, written) = sink();
    let transport = transport_with_sink(sink);

    transport.send(b"{\"v\":1}\n").expect("sends the record");

    assert_eq!(*written.lock().unwrap(), vec![b"{\"v\":1}\n".to_vec()]);
}

#[test]
fn send_rejects_a_record_without_a_trailing_newline() {
    let (sink, written) = sink();
    let transport = transport_with_sink(sink);

    let error = transport.send(b"{\"v\":1}").expect_err("rejected");

    assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    assert!(written.lock().unwrap().is_empty());
}

#[test]
fn send_rejects_more_than_one_record() {
    let (sink, written) = sink();
    let transport = transport_with_sink(sink);

    let error = transport.send(b"{}\n{}\n").expect_err("rejected");

    assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    assert!(written.lock().unwrap().is_empty());
}

#[test]
fn send_rejects_a_record_past_the_budget() {
    let (sink, written) = sink();
    let transport = transport_with_sink(sink);
    let mut line = vec![b'a'; (1 << 20) + 1];
    line.push(b'\n');

    let error = transport.send(&line).expect_err("rejected");

    assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    assert!(written.lock().unwrap().is_empty());
}

#[test]
fn send_fails_once_shutdown_closed_the_input() {
    let (sink, _written) = sink();
    let transport = transport_with_sink(sink);

    transport.shutdown();
    let error = transport.send(b"{}\n").expect_err("rejected");

    assert_eq!(error.kind(), io::ErrorKind::BrokenPipe);
}

#[test]
fn shutdown_can_run_twice() {
    let (sink, _written) = sink();
    let transport = transport_with_sink(sink);

    transport.shutdown();
    transport.shutdown();
}

#[test]
fn transport_is_send_and_sync() {
    fn assert_send_and_sync<T: Send + Sync>() {}

    assert_send_and_sync::<Transport>();
}
