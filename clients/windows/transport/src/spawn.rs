use std::io::{self, BufReader, Write};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::Mutex;

use crate::environment::scrub_environment;
use crate::job::JobHandle;
use crate::record::{RecordSink, RecordSource, read_bounded_line};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const INTERPRETER_PATH: &str = "python/python.exe";
const CORE_DIRECTORY: &str = "core";
const SERVER_MODULE: &str = "runtime/server.py";
const SERVER_PACKAGE: &str = "runtime/server/__main__.py";
const ARGUMENTS: [&str; 8] = ["-B", "-s", "-E", "-X", "utf8", "-u", "-m", "runtime.server"];

pub(crate) struct Started {
    pub(crate) sink: Box<dyn RecordSink>,
    pub(crate) source: Box<dyn RecordSource>,
    pub(crate) process: Child,
    pub(crate) job: JobHandle,
}

/// Starts the payload's interpreter as the core child.
pub(crate) fn start(payload: &Path) -> io::Result<Started> {
    if !payload.is_absolute() {
        return Err(missing("the payload path is not absolute"));
    }

    let interpreter = require_file(
        &payload.join(INTERPRETER_PATH),
        "the payload has no interpreter",
    )?;
    let core = require_server(&payload.join(CORE_DIRECTORY))?;
    let mut child = build_command(&interpreter, &core).spawn()?;

    match prepare(&mut child) {
        Ok((sink, source, job)) => Ok(Started {
            sink,
            source,
            process: child,
            job,
        }),
        Err(error) => {
            terminate(&mut child);
            Err(error)
        }
    }
}

fn prepare(
    child: &mut Child,
) -> io::Result<(Box<dyn RecordSink>, Box<dyn RecordSource>, JobHandle)> {
    let writer = take_pipe(child.stdin.take())?;
    let reader = take_pipe(child.stdout.take())?;
    let job = JobHandle::adopt(child)?;

    Ok((
        Box::new(PipeSink {
            writer: Mutex::new(writer),
        }),
        Box::new(PipeSource {
            reader: BufReader::new(reader),
        }),
        job,
    ))
}

fn build_command(interpreter: &Path, core: &Path) -> Command {
    let mut command = Command::new(interpreter);
    command.args(ARGUMENTS);
    command.current_dir(core);
    command.stdin(Stdio::piped());
    command.stdout(Stdio::piped());
    // A windowed client has no console to inherit, and the core duplicates descriptor 2 onto
    // descriptor 1 when it starts, so descriptor 2 must always be a valid, discarded stream.
    command.stderr(Stdio::null());
    scrub_environment(&mut command);
    command.creation_flags(CREATE_NO_WINDOW);
    command
}

fn terminate(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

fn require_file(path: &Path, reason: &str) -> io::Result<PathBuf> {
    if path.is_file() {
        Ok(path.to_path_buf())
    } else {
        Err(missing(reason))
    }
}

fn require_server(core: &Path) -> io::Result<PathBuf> {
    if core.join(SERVER_MODULE).is_file() || core.join(SERVER_PACKAGE).is_file() {
        Ok(core.to_path_buf())
    } else {
        Err(missing("the payload has no runtime server"))
    }
}

fn take_pipe<T>(pipe: Option<T>) -> io::Result<T> {
    pipe.ok_or_else(|| io::Error::new(io::ErrorKind::BrokenPipe, "the core pipe is missing"))
}

fn missing(reason: &str) -> io::Error {
    io::Error::new(io::ErrorKind::NotFound, reason)
}

struct PipeSink {
    writer: Mutex<ChildStdin>,
}

impl RecordSink for PipeSink {
    fn write_record(&self, line: &[u8]) -> io::Result<()> {
        let mut writer = self
            .writer
            .lock()
            .map_err(|_| io::Error::new(io::ErrorKind::BrokenPipe, "the core input is closed"))?;
        writer.write_all(line)
    }
}

struct PipeSource {
    reader: BufReader<ChildStdout>,
}

impl RecordSource for PipeSource {
    fn read_record(&mut self, limit: usize) -> io::Result<Option<Vec<u8>>> {
        read_bounded_line(&mut self.reader, limit)
    }
}
