from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Protocol, Sequence

from .linepipe import ByteReader, LinePipe

RESULT_WAIT_IN_SECONDS = 5.0
TIMEOUT_MESSAGE = "the planner program did not answer in time"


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
        """Wait for the program to exit and return its code and standard error."""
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
        """Wait for the program to exit and return its code and bounded standard error."""
        try:
            code = self._process.wait(timeout=RESULT_WAIT_IN_SECONDS)
        except subprocess.TimeoutExpired:
            self.stop()
            code = self._process.wait()

        return ProcessResult(code, self._pipe.stderr_text())

    def stop(self) -> None:
        """Kill the program, close its pipes and stop its reader threads."""
        if self._process.poll() is None:
            self._process.kill()

        self._close_stdin()
        self._pipe.close()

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
    """Run a planner program with the environment Freefall was started with, in its own directory."""
    return Subprocess(argv, cwd, dict(os.environ), timeout_in_seconds)
