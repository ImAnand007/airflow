from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Callable, Protocol

WRITE_CHUNK_BYTES = 16_384
INPUT_THREAD_NAME = "planner-stdin"
CLOSED_MESSAGE = "the planner program's input is closed"


class InputWriter(Protocol):
    closed: bool

    def write(self, data: bytes) -> int:
        """Write bytes to the program's standard input."""
        ...

    def flush(self) -> None:
        """Flush written input to the program."""
        ...

    def close(self) -> None:
        """Close standard input."""
        ...


@dataclass
class PendingWrite:
    data: bytes
    deadline: float
    is_completed: bool = False
    is_abandoned: bool = False
    error: Exception | None = None


class BoundedInputWriter:
    def __init__(self, stdin: InputWriter, clock: Callable[[], float],
                 chunk_size: int = WRITE_CHUNK_BYTES) -> None:
        self._stdin = stdin
        self._clock = clock
        self._chunk_size = chunk_size
        self._condition = threading.Condition()
        self._queue: deque[PendingWrite] = deque()
        self._thread: threading.Thread | None = None
        self._active: PendingWrite | None = None
        self._is_cancelled = False
        self._is_closed = False

    def write(self, data: bytes, deadline: float) -> None:
        """Write and flush one message before the deadline, without blocking on a full pipe."""
        request = PendingWrite(data=data, deadline=deadline)
        with self._condition:
            if self._is_cancelled:
                raise OSError(CLOSED_MESSAGE)

            self._queue.append(request)
            self._condition.notify_all()
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name=INPUT_THREAD_NAME, daemon=True)
                self._thread.start()

            self._wait_for_request_locked(request)

        if request.error is not None:
            raise request.error

    def close_if_unused(self) -> None:
        """Close standard input directly only when no writer thread owns it."""
        should_close = False
        with self._condition:
            if self._thread is not None or self._is_closed:
                return

            self._is_cancelled = True
            self._is_closed = True
            should_close = True

        if should_close:
            self._close_stdin()

    def cancel(self) -> None:
        """Stop accepting writes and let the writer thread close standard input."""
        should_close = False
        with self._condition:
            if not self._is_cancelled:
                self._is_cancelled = True
                error = OSError(CLOSED_MESSAGE)
                if self._active is not None:
                    self._complete_locked(self._active, error)

                while self._queue:
                    self._complete_locked(self._queue.popleft(), error)

                self._condition.notify_all()

            if self._thread is None and not self._is_closed:
                self._is_closed = True
                should_close = True

        if should_close:
            self._close_stdin()

    def join_until(self, deadline: float) -> bool:
        """Wait for the writer thread to close standard input before the deadline."""
        with self._condition:
            thread = self._thread

        if thread is None:
            return True

        remaining_in_seconds = max(0.0, deadline - self._clock())
        thread.join(timeout=remaining_in_seconds)

        return not thread.is_alive()

    def _wait_for_request_locked(self, request: PendingWrite) -> None:
        while not request.is_completed:
            if self._is_cancelled:
                raise OSError(CLOSED_MESSAGE)

            remaining_in_seconds = request.deadline - self._clock()
            if remaining_in_seconds <= 0:
                request.is_abandoned = True
                self._complete_locked(request, TimeoutError())
                raise TimeoutError

            self._condition.wait(timeout=remaining_in_seconds)

    def _run(self) -> None:
        try:
            while self._serve_one_request():
                pass
        except Exception as error:
            self._fail_active_and_pending(error)
        finally:
            self._close_stdin()
            with self._condition:
                self._is_closed = True
                self._is_cancelled = True
                self._condition.notify_all()

    def _serve_one_request(self) -> bool:
        request = self._take_request()
        if request is None:
            return False

        try:
            self._write_request(request)
        except Exception as error:
            self._finish_request(request, error)
            raise

        self._finish_request(request, None)
        with self._condition:
            return not self._is_cancelled

    def _take_request(self) -> PendingWrite | None:
        with self._condition:
            while not self._is_cancelled:
                if not self._queue:
                    self._condition.wait()
                    continue

                request = self._queue.popleft()
                if request.is_completed or request.is_abandoned:
                    continue

                if self._clock() >= request.deadline:
                    self._complete_locked(request, TimeoutError())
                    continue

                self._active = request
                return request

            return None

    def _write_request(self, request: PendingWrite) -> None:
        for start in range(0, len(request.data), self._chunk_size):
            if not self._ensure_active(request):
                return

            self._write_chunk(request, request.data[start:start + self._chunk_size])

        if not self._ensure_active(request):
            return

        self._stdin.flush()

    def _write_chunk(self, request: PendingWrite, chunk: bytes) -> None:
        written = 0
        while written < len(chunk):
            if not self._ensure_active(request):
                return

            count = self._stdin.write(chunk[written:])
            if not isinstance(count, int) or count <= 0:
                raise OSError(CLOSED_MESSAGE)

            written += count

    def _ensure_active(self, request: PendingWrite) -> bool:
        with self._condition:
            if self._is_cancelled or request.is_abandoned or request.is_completed:
                return False

            if self._clock() >= request.deadline:
                self._complete_locked(request, TimeoutError())
                return False

            return True

    def _finish_request(self, request: PendingWrite, error: Exception | None) -> None:
        with self._condition:
            self._complete_locked(request, error)
            if self._active is request:
                self._active = None

    def _complete_locked(self, request: PendingWrite, error: Exception | None) -> None:
        if request.is_completed:
            return

        request.error = error
        request.is_completed = True
        request.data = b""
        self._condition.notify_all()

    def _fail_active_and_pending(self, error: Exception) -> None:
        with self._condition:
            self._is_cancelled = True
            if self._active is not None:
                self._complete_locked(self._active, error)

            while self._queue:
                self._complete_locked(self._queue.popleft(), error)

            self._condition.notify_all()

    def _close_stdin(self) -> None:
        try:
            self._stdin.close()
        except OSError:
            return
