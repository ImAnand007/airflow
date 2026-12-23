from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import copy_context
from dataclasses import replace

from .enums import Outcome
from .limits import LONGEST_KEPT_IN_SECONDS, LONGEST_LETTING_GO_IN_SECONDS, STOP_ASKED_EVERY_IN_SECONDS
from .pilot import Pilot


class Keeper:
    def __init__(self, acting: Callable[[], AbstractContextManager[object]], stopped: Callable[[], bool]) -> None:
        """Keep a mover off what is in its way, on a thread, until the next line comes.

        Args:
            acting: What an action of the agent runs in, so that the person who takes over is noticed.
            stopped: Whether the request is over, which ends any wait.
        """
        self._acting, self._stopped = acting, stopped
        self._is_over = threading.Event()
        self._thread: threading.Thread | None = None
        self.fault: Exception | None = None      # what ended it by itself, which nobody else would hear of

    @property
    def is_running(self) -> bool:
        """Whether it still looks at the mover."""
        return self._thread is not None and self._thread.is_alive()

    def start(self, pilot: Pilot) -> None:
        """Go on with a pilot from where it is; it is this one's alone until `stop` says that it ended."""
        senses, is_over = pilot.senses, self._is_over.is_set

        def halted() -> Outcome | None:
            outcome = Outcome.STOPPED if is_over() else senses.halted()
            return Outcome.STOPPED if is_over() else outcome

        pilot.senses = replace(senses, halted=halted, rest=time.sleep,
                               press=lambda key: not is_over() and senses.press(key))
        self._thread = threading.Thread(target=copy_context().run, args=(self._keep, pilot), daemon=True)
        self._thread.start()

    def stop(self) -> bool:
        """End it, and wait until its last look or key is over; whether it was in time. It sends no key after this."""
        self._is_over.set()

        return self._thread is None or has_ended(self._thread, self._stopped, LONGEST_LETTING_GO_IN_SECONDS)

    def _keep(self, pilot: Pilot) -> None:
        try:
            with self._acting():
                pilot.keep(LONGEST_KEPT_IN_SECONDS)
        except Exception as error:  # noqa: BLE001 - whoever stops it is told
            self.fault = error


def has_ended(thread: threading.Thread, stopped: Callable[[], bool], seconds: float) -> bool:
    """Wait for a thread for this long at most, and only for a moment more once the request is over."""
    for _ in range(round(seconds / STOP_ASKED_EVERY_IN_SECONDS)):
        is_last = stopped()
        thread.join(STOP_ASKED_EVERY_IN_SECONDS)
        if is_last or not thread.is_alive():
            break

    return not thread.is_alive()
