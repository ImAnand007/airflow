from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, wait
from contextvars import copy_context
from threading import Thread

from .enums import Outcome
from .limits import LONGEST_ASKING_IN_SECONDS, STOP_ASKED_EVERY_IN_SECONDS, WINDOW_ASKED_EVERY_IN_SECONDS


class Guard:
    def __init__(self, stopped: Callable[[], bool], is_same_window: Callable[[], bool],
                 clock: Callable[[], float]) -> None:
        """Tell whether steering has to end: the stop is asked every time, the window a few times a second.

        An app that is busy drawing may take longer to say which window it has in front than a turn may be late, so the
        window is asked on a thread. An answer that does not come is waited for before anything else is sent.
        """
        self._stopped, self._is_same_window, self._clock = stopped, is_same_window, clock
        self._answer: Future[bool] | None = None
        self._asked_at = 0.0

    def __call__(self) -> Outcome | None:
        """Why it has to end now, None while it may go on."""
        if self._stopped():
            return Outcome.STOPPED
        if self._answer is None:
            self._ask()

        waited = self._clock() - self._asked_at
        if not self._answer.done() and waited < LONGEST_ASKING_IN_SECONDS:
            return None
        while not self._answer.done():
            if self._stopped():
                return Outcome.STOPPED
            wait((self._answer,), STOP_ASKED_EVERY_IN_SECONDS)
        if self._answer.exception() is not None or not self._answer.result():
            return Outcome.LOST
        if waited >= WINDOW_ASKED_EVERY_IN_SECONDS:
            self._ask()

        return None

    def _ask(self) -> None:
        self._answer, self._asked_at = Future(), self._clock()
        Thread(target=copy_context().run, args=(self._find_out, self._answer), daemon=True).start()

    def _find_out(self, answer: Future[bool]) -> None:
        try:
            answer.set_result(self._is_same_window())
        except Exception as error:  # noqa: BLE001 - a window that cannot be asked about counts as lost
            answer.set_exception(error)
