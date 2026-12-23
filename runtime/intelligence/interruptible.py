from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextvars import copy_context
from dataclasses import dataclass, replace
from queue import Empty, SimpleQueue

from ..actions import Action
from ..errors import Interrupted
from ..planner import Call

CHECKED_EVERY_IN_SECONDS = 0.05
LONGEST_ENDING_IN_SECONDS = 0.05     # for a reply to end by itself and tell its cost, once nobody wants it


@dataclass(frozen=True)
class _Answer:
    action: Action | None = None
    error: BaseException | None = None


class InterruptibleReply:
    def __init__(self, lines: Iterator[Action], check_current: Callable[[], None],
                 end_source: Callable[[], None] | None = None) -> None:
        """Take the lines of a reply from a thread, so that whoever waits for one can stop waiting.

        A line is only read when it is asked for, so what the planner counts as given is what was taken. A reply that
        does not end when it is left goes on by itself until its own time limit, and `is_abandoned` says so.

        Args:
            lines: The reply. Only the thread touches it while a line is awaited.
            check_current: Raises when the request is no longer wanted; asked again and again during a wait.
            end_source: What ends the program that writes the reply, if one does, without waiting for it.
        """
        self._lines, self._check_current, self._end_source = lines, check_current, end_source
        self._asked: SimpleQueue[bool] = SimpleQueue()
        self._given: SimpleQueue[_Answer] = SimpleQueue()
        self._is_reading = False
        self.is_abandoned = False

    def __iter__(self) -> InterruptibleReply:
        return self

    def __next__(self) -> Action:
        if self.is_abandoned:
            raise StopIteration
        if not self._is_reading:
            self._start()

        answer = self._ask(True)
        if answer.error is not None:
            raise answer.error

        return answer.action

    def check_awaited(self) -> None:
        """For the thread that reads: stop when the reply was left, even if what stopped it is over by now."""
        if self.is_abandoned:
            raise Interrupted("Nobody waits for this reply")

        self._check_current()

    def close(self) -> None:
        """End the reply where it is, waiting for it only while the request is wanted."""
        if self.is_abandoned:
            return
        if not self._is_reading:
            _close(self._lines)
            return

        try:
            answer = self._ask(False)
        except Interrupted:
            return
        if answer.error is not None:
            raise answer.error

    def _start(self) -> None:
        self._is_reading = True
        threading.Thread(target=copy_context().run, args=(self._read,), name="planner-reply", daemon=True).start()

    def _ask(self, is_for_a_line: bool) -> _Answer:
        self._asked.put(is_for_a_line)
        try:
            while (answer := self._answer_within(CHECKED_EVERY_IN_SECONDS)) is None:
                self._check_current()
        except BaseException:
            self._leave()
            raise

        return answer

    def _answer_within(self, seconds: float) -> _Answer | None:
        try:
            answer = self._given.get(timeout=seconds)
        except Empty:
            return None

        self._is_reading = answer.action is not None
        return answer

    def _leave(self) -> None:
        if self._end_source is not None:
            self._end_source()

        self.is_abandoned = self._answer_within(LONGEST_ENDING_IN_SECONDS) is None
        if self.is_abandoned:
            self._asked.put(False)

    def _read(self) -> None:
        while self._asked.get():
            try:
                action = next(self._lines)
            except BaseException as error:  # noqa: BLE001  raised again where the line is awaited
                self._given.put(_Answer(error=error))
                return

            self._given.put(_Answer(action))

        try:
            _close(self._lines)
        except BaseException as error:  # noqa: BLE001  as above
            self._given.put(_Answer(error=error))
        else:
            self._given.put(_Answer())


def left_call(call: Call, sent_at: float) -> Call:
    """The record of a reply nobody waits for any more, apart from the one its thread may still write on."""
    waited_ms = round((time.perf_counter() - sent_at) * 1e3, 1)

    return replace(call, ms_total=waited_ms, errors=list(call.errors), unsettled=list(call.unsettled))


def _close(lines: Iterator[Action]) -> None:
    close = getattr(lines, "close", None)
    if close is not None:
        close()
