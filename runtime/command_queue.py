from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    text: str
    lang: str
    generation: int


def signal_stop(service: object | None) -> None:
    """Set the service stop flag when the service has one."""
    flag = getattr(service, "stop_flag", None)
    if flag is not None:
        flag.set()


class CommandQueue:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._jobs: deque[Command] = deque()
        self._in_flight = 0
        self._generation = 0
        self._closed = False

    def empty(self) -> bool:
        """Whether no typed command is waiting."""
        with self._condition:
            return not self._jobs

    def is_busy(self) -> bool:
        """Whether a typed command is waiting or being carried out."""
        with self._condition:
            return bool(self._jobs) or self._in_flight > 0

    def put(self, text: str, lang: str) -> None:
        """Queue one command under the current cancellation generation."""
        with self._condition:
            if self._closed:
                return
            self._jobs.append(Command(text, lang, self._generation))
            self._condition.notify()

    def take(self) -> Command | None:
        """Wait for the next queued command, or None once the queue is closed."""
        with self._condition:
            while not self._jobs and not self._closed:
                self._condition.wait()
            if self._closed:
                return None
            command = self._jobs.popleft()
            self._in_flight += 1
            return command

    def work(self, execute: Callable[[str, str, int], None], report: Callable[[Exception], None]) -> None:
        """Run queued commands until close, reporting failures of still-current ones."""
        while True:
            command = self.take()
            if command is None:
                return

            generation = command.generation
            try:
                execute(command.text, command.lang, generation)
            except Exception as error:  # noqa: BLE001  a failed command is reported, never fatal
                command = None
                if self.is_current(generation):
                    report(error.with_traceback(None))
                continue
            finally:
                self._complete()
                command = None

    def _complete(self) -> None:
        with self._condition:
            if self._in_flight > 0:
                self._in_flight -= 1

    def cancel(self) -> int:
        """Forget every waiting command and advance the cancellation generation."""
        with self._condition:
            self._generation += 1
            self._jobs.clear()
            return self._generation

    def generation(self) -> int:
        """The current cancellation generation."""
        with self._condition:
            return self._generation

    def is_current(self, generation: int) -> bool:
        """Whether no cancellation or close has happened since the generation was taken."""
        with self._condition:
            return not self._closed and generation == self._generation

    def is_closed(self) -> bool:
        """Whether the queue has been closed."""
        with self._condition:
            return self._closed

    def run_when_current(self, generation: int, action: Callable[[], None]) -> bool:
        """Run an action while the generation is current and report whether it stayed current."""
        with self._condition:
            if self._closed or generation != self._generation:
                return False

        action()

        with self._condition:
            return not self._closed and generation == self._generation

    def start_if_current(self, generation: int, stop_flag: object | None) -> bool:
        """Clear the stop flag only while the command is still current."""
        with self._condition:
            if self._closed or generation != self._generation:
                return False

            clear = getattr(stop_flag, "clear", None)
            if clear is not None:
                clear()

            return True

    def close(self) -> None:
        """Drop waiting commands, invalidate generations and wake the worker to end."""
        with self._condition:
            self._generation += 1
            self._jobs.clear()
            self._closed = True
            self._condition.notify_all()
