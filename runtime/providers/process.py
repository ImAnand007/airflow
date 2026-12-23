from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Protocol, Sequence

from .child_environment import planner_environment
from .input_writer import BoundedInputWriter, InputWriter
from .linepipe import ByteReader, LinePipe

RESULT_WAIT_IN_SECONDS = 5.0
STOP_WAIT_IN_SECONDS = 1.0
TIMEOUT_MESSAGE = "the planner program did not answer in time"
RESULT_TIMEOUT_MESSAGE = "the planner program did not exit in time"


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stderr: str


class Process(Protocol):
    def lines(self) -> Iterator[str]:
        """Yield the program's standard output, one line at a time.

        Raises:
            TimeoutError: when the program produces nothing within its timeout.
        """
        ...

    def send(self, text: str) -> None:
        """Write one message to the program's standard input."""
        ...

    def result(self) -> ProcessResult:
        """Wait for the program to exit and return its code and standard error.

        Raises:
            TimeoutError: when the program does not exit within its deadline.
        """
        ...

    def stop(self) -> None:
        """End the program."""
        ...

    def kill(self) -> None:
        """End the program at once, leaving its pipes to whoever reads them."""
        ...


Runner = Callable[[Sequence[str], str, float], Process]


class SpawnedProcess(Protocol):
    stdin: InputWriter | None
    stdout: ByteReader
    stderr: ByteReader

    def poll(self) -> int | None:
        """Return the exit code, or None while the program runs."""
        ...

    def kill(self) -> None:
        """Terminate the program."""
        ...

    def wait(self, timeout: float | None = None) -> int:
        """Wait for the program to exit and return its code."""
        ...


Spawner = Callable[..., SpawnedProcess]


class Subprocess:
    def __init__(self, argv: Sequence[str], cwd: str, environment: dict[str, str], timeout_in_seconds: float,
                 spawn: Spawner = subprocess.Popen, clock: Callable[[], float] = time.monotonic):
        self._process = spawn(list(argv), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, cwd=cwd, env=environment, shell=False)
        self._timeout_in_seconds = timeout_in_seconds
        self._clock = clock
        self._deadline: float | None = None
        self._deadline_lock = threading.Lock()
        self._input_lock = threading.Lock()
        self._sent = False
        stdin = self._process.stdin
        self._writer = None if stdin is None else BoundedInputWriter(stdin, clock)
        self._pipe = LinePipe(self._process.stdout, self._process.stderr, clock=clock)
        self._stop_lock = threading.Lock()
        self._is_stopped = False
        self._exit_code: int | None = None

    def lines(self) -> Iterator[str]:
        """Yield the program's standard output lines within its absolute timeout."""
        self._close_input_if_unused()

        try:
            yield from self._pipe.lines(self._shared_deadline())
        except TimeoutError:
            self.stop()
            raise TimeoutError(TIMEOUT_MESSAGE) from None
        except Exception:
            self.stop()
            raise

    def send(self, text: str) -> None:
        """Write one UTF-8 message to standard input within the shared timeout."""
        writer = self._writer
        if writer is None:
            return

        with self._input_lock:
            self._sent = True

        deadline = self._shared_deadline()
        try:
            writer.write(text.encode("utf-8"), deadline)
        except TimeoutError:
            self.stop()
            raise TimeoutError(TIMEOUT_MESSAGE) from None

    def result(self) -> ProcessResult:
        """Wait for the program to exit within its deadline and return its code and standard error.

        Raises:
            TimeoutError: when the program does not exit within its deadline.
        """
        started = self._clock()
        total_deadline = started + RESULT_WAIT_IN_SECONDS + STOP_WAIT_IN_SECONDS
        code = self._wait_for_exit(started + RESULT_WAIT_IN_SECONDS)

        if code is None:
            stop_deadline = min(self._clock() + STOP_WAIT_IN_SECONDS, total_deadline)
            code = self._stop_until(stop_deadline)
        else:
            deadline = min(self._clock() + STOP_WAIT_IN_SECONDS, total_deadline)
            self._close_writer_until(deadline)

        if code is None:
            raise TimeoutError(RESULT_TIMEOUT_MESSAGE)

        return ProcessResult(code, self._pipe.stderr_text())

    def stop(self) -> None:
        """Kill the program, wait within a bound for it to exit, and close its pipes."""
        self._stop_until(self._clock() + STOP_WAIT_IN_SECONDS)

    def kill(self) -> None:
        """Kill the program without waiting: whoever reads it finds the end of its output."""
        self._kill_if_running()

    def _stop_until(self, deadline: float) -> int | None:
        with self._stop_lock:
            if self._is_stopped:
                return self._exit_code

            self._is_stopped = True
            self._cancel_writer()
            self._kill_if_running()
            self._exit_code = self._wait_for_exit(deadline)
            self._join_writer(deadline)
            self._pipe.close()

            return self._exit_code

    def _shared_deadline(self) -> float:
        with self._deadline_lock:
            if self._deadline is None:
                self._deadline = self._clock() + self._timeout_in_seconds
            return self._deadline

    def _close_input_if_unused(self) -> None:
        with self._input_lock:
            if self._sent or self._writer is None:
                return

            writer = self._writer

        writer.close_if_unused()

    def _cancel_writer(self) -> None:
        if self._writer is not None:
            self._writer.cancel()

    def _join_writer(self, deadline: float) -> None:
        if self._writer is not None:
            self._writer.join_until(deadline)

    def _close_writer_until(self, deadline: float) -> None:
        self._cancel_writer()
        self._join_writer(deadline)

    def _kill_if_running(self) -> None:
        if self._process.poll() is None:
            self._process.kill()

    def _wait_for_exit(self, deadline: float) -> int | None:
        remaining_in_seconds = max(0.0, deadline - self._clock())

        try:
            return self._process.wait(timeout=remaining_in_seconds)
        except subprocess.TimeoutExpired:
            return None


def subprocess_runner(argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> Process:
    """Run a planner program with only the allowlisted session environment, in its own directory."""
    return Subprocess(argv, cwd, planner_environment(os.environ), timeout_in_seconds)
