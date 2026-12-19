from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Protocol, Sequence

from .child_environment import planner_environment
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


Runner = Callable[[Sequence[str], str, float], Process]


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
        self._sent = False
        self._pipe = LinePipe(self._process.stdout, self._process.stderr, clock=clock)
        self._stop_lock = threading.Lock()
        self._is_stopped = False
        self._exit_code: int | None = None

    def lines(self) -> Iterator[str]:
        """Yield the program's standard output lines within its absolute timeout."""
        if not self._sent and self._process.stdin is not None:
            self._process.stdin.close()

        if self._deadline is None:
            self._deadline = self._clock() + self._timeout_in_seconds

        try:
            yield from self._pipe.lines(self._deadline)
        except TimeoutError:
            self.stop()
            raise TimeoutError(TIMEOUT_MESSAGE) from None
        except Exception:
            self.stop()
            raise

    def send(self, text: str) -> None:
        """Write one UTF-8 message to the program's standard input."""
        stdin = self._process.stdin
        if stdin is None:
            return

        self._sent = True
        stdin.write(text.encode("utf-8"))
        stdin.flush()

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

        if code is None:
            raise TimeoutError(RESULT_TIMEOUT_MESSAGE)

        return ProcessResult(code, self._pipe.stderr_text())

    def stop(self) -> None:
        """Kill the program, wait within a bound for it to exit, and close its pipes."""
        self._stop_until(self._clock() + STOP_WAIT_IN_SECONDS)

    def _stop_until(self, deadline: float) -> int | None:
        with self._stop_lock:
            if self._is_stopped:
                return self._exit_code

            self._is_stopped = True
            self._kill_if_running()
            self._exit_code = self._wait_for_exit(deadline)
            self._close_stdin()
            self._pipe.close()

            return self._exit_code

    def _kill_if_running(self) -> None:
        if self._process.poll() is None:
            self._process.kill()

    def _wait_for_exit(self, deadline: float) -> int | None:
        remaining_in_seconds = max(0.0, deadline - self._clock())

        try:
            return self._process.wait(timeout=remaining_in_seconds)
        except subprocess.TimeoutExpired:
            return None

    def _close_stdin(self) -> None:
        stdin = self._process.stdin
        if stdin is None or stdin.closed:
            return

        try:
            stdin.close()
        except OSError:
            # The killed program may already have closed its input.
            return


def subprocess_runner(argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> Process:
    """Run a planner program with only the allowlisted session environment, in its own directory."""
    return Subprocess(argv, cwd, planner_environment(os.environ), timeout_in_seconds)
