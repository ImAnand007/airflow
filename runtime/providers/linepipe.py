from __future__ import annotations

import codecs
import io
import threading
import time
from collections import deque
from typing import Callable, Iterator, Protocol, runtime_checkable

READ_SIZE = 8192
MAX_QUEUED_CHUNKS = 32
MAX_LINE_BYTES = 1_048_576
MAX_STDERR_BYTES = 16_384
JOIN_TIMEOUT_IN_SECONDS = 1.0
STDOUT_THREAD_NAME = "planner-stdout"
STDERR_THREAD_NAME = "planner-stderr"
LINE_TOO_LONG_MESSAGE = f"the planner program wrote a line longer than {MAX_LINE_BYTES} bytes"
INVALID_UTF8_MESSAGE = "the planner program wrote output that is not valid UTF-8"


class OutputError(ValueError):
    pass


class OutputLineTooLong(OutputError):
    pass


class InvalidOutput(OutputError):
    pass


class ByteReader(Protocol):
    def read1(self, size: int) -> bytes:
        """Read up to size available bytes without waiting for more output."""
        ...

    def close(self) -> None:
        """Close the stream so a blocked reader returns."""
        ...


@runtime_checkable
class InterruptibleByteReader(ByteReader, Protocol):
    def interrupt(self) -> None:
        """Unblock a pending read1 without waiting for the close lock."""
        ...


class LinePipe:
    def __init__(self, stdout: ByteReader, stderr: ByteReader, clock: Callable[[], float] = time.monotonic):
        self._stdout = stdout
        self._stderr = stderr
        self._clock = clock
        self._condition = threading.Condition()
        self._chunks: deque[bytes | BaseException] = deque()
        self._stdout_finished = False
        self._cancelled = False
        self._closed = False
        self._stderr_lock = threading.Lock()
        self._stderr_bytes = bytearray()
        self._stderr_error: Exception | None = None
        self._stdout_thread = threading.Thread(target=self._drain_stdout, name=STDOUT_THREAD_NAME, daemon=True)
        self._stderr_thread = threading.Thread(target=self._drain_stderr, name=STDERR_THREAD_NAME, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def lines(self, deadline: float | None = None) -> Iterator[str]:
        """Yield lines as UTF-8 text until end of output or the deadline.

        Args:
            deadline: absolute clock value at which waiting raises TimeoutError.

        Raises:
            TimeoutError: when the deadline passes before the next line or end of output.
            OutputLineTooLong: when one line exceeds MAX_LINE_BYTES.
            InvalidOutput: when output bytes are not valid UTF-8.
        """
        pending = bytearray()
        while True:
            if not self._should_yield_line(deadline):
                return

            chunk = self._take_chunk(deadline)
            if chunk is None:
                if pending and self._should_yield_line(deadline):
                    yield self._decode_line(bytes(pending))
                return

            if isinstance(chunk, BaseException):
                raise chunk

            pending.extend(chunk)
            while (newline_index := pending.find(b"\n")) >= 0:
                if not self._should_yield_line(deadline):
                    return
                line = bytes(pending[: newline_index + 1])
                del pending[: newline_index + 1]
                yield self._decode_line(line)

            if len(pending) > MAX_LINE_BYTES:
                raise OutputLineTooLong(LINE_TOO_LONG_MESSAGE)

    def _should_yield_line(self, deadline: float | None) -> bool:
        if not self._is_active():
            return False

        if deadline is not None and self._clock() >= deadline:
            raise TimeoutError

        return True

    def stderr_text(self) -> str:
        """Wait for standard error to finish draining and return its bounded UTF-8 text."""
        self._stderr_thread.join(timeout=JOIN_TIMEOUT_IN_SECONDS)

        with self._stderr_lock:
            error = self._stderr_error
            raw = bytes(self._stderr_bytes)

        if error is not None:
            raise error

        decoder = codecs.getincrementaldecoder("utf-8")("replace")

        return decoder.decode(raw, final=False)

    def close(self) -> None:
        """Stop draining, release both streams and wait within a bound for the reader threads."""
        with self._condition:
            if self._closed:
                return

            self._closed = True
            self._cancelled = True
            self._chunks.clear()
            self._condition.notify_all()

        self._release_reader(self._stdout)
        self._release_reader(self._stderr)
        self._join_readers()

    def _release_reader(self, reader: ByteReader) -> None:
        if isinstance(reader, InterruptibleByteReader):
            reader.interrupt()
            return

        if isinstance(reader, io.BufferedReader):
            return

        reader.close()

    def _join_readers(self) -> None:
        deadline = time.monotonic() + JOIN_TIMEOUT_IN_SECONDS
        for thread in (self._stderr_thread, self._stdout_thread):
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(timeout=remaining)

    @staticmethod
    def _decode_line(raw: bytes) -> str:
        if len(raw) > MAX_LINE_BYTES:
            raise OutputLineTooLong(LINE_TOO_LONG_MESSAGE)

        if raw.endswith(b"\r\n"):
            raw = raw[:-2] + b"\n"

        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise InvalidOutput(INVALID_UTF8_MESSAGE) from error

    def _take_chunk(self, deadline: float | None) -> bytes | BaseException | None:
        with self._condition:
            self._wait_for_chunk(deadline)
            if not self._chunks:
                return None

            chunk = self._chunks.popleft()
            self._condition.notify_all()

            return chunk

    def _wait_for_chunk(self, deadline: float | None) -> None:
        while not self._chunks and not self._stdout_finished and not self._cancelled:
            if deadline is None:
                self._condition.wait()
                continue

            remaining = deadline - self._clock()
            if remaining <= 0:
                raise TimeoutError

            self._condition.wait(timeout=remaining)

    def _drain_stdout(self) -> None:
        try:
            self._read_stdout()
        finally:
            self._close_reader(self._stdout, self._record_stdout_error)

    def _read_stdout(self) -> None:
        while self._wait_for_stdout_space():
            try:
                chunk = self._stdout.read1(READ_SIZE)
            except (OSError, ValueError) as error:
                self._record_stdout_error(error)
                return

            if not chunk:
                self._finish_stdout()
                return

            self._append_chunk(chunk)

    @staticmethod
    def _close_reader(reader: ByteReader, record_error: Callable[[Exception], None]) -> None:
        if not isinstance(reader, io.BufferedReader) and not isinstance(reader, InterruptibleByteReader):
            return

        try:
            reader.close()
        except (OSError, ValueError) as error:
            record_error(error)

    def _wait_for_stdout_space(self) -> bool:
        with self._condition:
            while len(self._chunks) >= MAX_QUEUED_CHUNKS and not self._cancelled:
                self._condition.wait()

            return not self._cancelled

    def _append_chunk(self, chunk: bytes) -> None:
        with self._condition:
            if self._cancelled:
                return

            self._chunks.append(chunk)
            self._condition.notify_all()

    def _record_stdout_error(self, error: Exception) -> None:
        with self._condition:
            if self._cancelled:
                return

            self._chunks.append(error)
            self._condition.notify_all()

    def _finish_stdout(self) -> None:
        with self._condition:
            self._stdout_finished = True
            self._condition.notify_all()

    def _drain_stderr(self) -> None:
        try:
            self._read_stderr()
        finally:
            self._close_reader(self._stderr, self._record_stderr_error)

    def _read_stderr(self) -> None:
        while self._is_active():
            try:
                chunk = self._stderr.read1(READ_SIZE)
            except (OSError, ValueError) as error:
                self._record_stderr_error(error)
                return

            if not chunk:
                return

            self._store_stderr(chunk)

    def _is_active(self) -> bool:
        with self._condition:
            return not self._cancelled

    def _record_stderr_error(self, error: Exception) -> None:
        if not self._is_active():
            return

        with self._stderr_lock:
            self._stderr_error = error

    def _store_stderr(self, chunk: bytes) -> None:
        with self._stderr_lock:
            remaining = MAX_STDERR_BYTES - len(self._stderr_bytes)
            if remaining > 0:
                self._stderr_bytes.extend(chunk[:remaining])
