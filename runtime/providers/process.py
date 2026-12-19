from __future__ import annotations

import os
import select
import subprocess
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Protocol, Sequence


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


class Subprocess:
    def __init__(self, argv: Sequence[str], cwd: str, environment: dict[str, str], timeout_in_seconds: float):
        self._process = subprocess.Popen(list(argv), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, cwd=cwd, env=environment, shell=False)
        self._timeout_in_seconds = timeout_in_seconds
        self._deadline: float | None = None
        self._sent = False

    def lines(self) -> Iterator[str]:
        if not self._sent and self._process.stdin is not None:
            self._process.stdin.close()
        if self._deadline is None:
            self._deadline = time.monotonic() + self._timeout_in_seconds

        while True:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                self.stop()
                raise TimeoutError("the planner program did not answer in time")

            readable, _, _ = select.select([self._process.stdout], [], [], remaining)
            if not readable:
                self.stop()
                raise TimeoutError("the planner program did not answer in time")

            line = self._process.stdout.readline()
            if line == "":
                return

            yield line

    def send(self, text: str) -> None:
        if self._process.stdin is None:
            return

        self._sent = True
        self._process.stdin.write(text)
        self._process.stdin.flush()

    def result(self) -> ProcessResult:
        try:
            code = self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.stop()
            code = self._process.wait()

        return ProcessResult(code, self._process.stderr.read() or "")

    def stop(self) -> None:
        if self._process.poll() is None:
            self._process.kill()


def subprocess_runner(argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> Process:
    """Run a planner program with the environment Freefall was started with, in its own directory."""
    return Subprocess(argv, cwd, dict(os.environ), timeout_in_seconds)
