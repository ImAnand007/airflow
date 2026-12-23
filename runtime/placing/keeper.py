from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import copy_context
from dataclasses import replace

from ..steering.enums import Outcome
from ..steering.keeper import has_ended
from .limits import LONGEST_KEPT_IN_SECONDS, LONGEST_LETTING_GO_IN_SECONDS
from .standin import StandIn


class Keeper:
    def __init__(self, acting: Callable[[], AbstractContextManager[object]], stopped: Callable[[], bool]) -> None:
        """Place what no line comes in time for, on a thread, until the next line comes.

        Args:
            acting: What an action of the agent runs in, so that the person who takes over is noticed.
            stopped: Whether the request is over, which ends any wait.
        """
        self._acting, self._stopped = acting, stopped
        self._is_over, self._is_left = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self.fault: Exception | None = None      # what ended it by itself, which nobody else would hear of

    def start(self, stand_in: StandIn) -> None:
        """Go on from where it is; its placer is this one's alone until `stop` says that it ended."""
        senses, is_left = stand_in.placer.senses, self._is_left.is_set

        def halted() -> Outcome | None:
            return Outcome.STOPPED if is_left() else senses.halted()

        stand_in.placer.senses = replace(senses, halted=halted, rest=time.sleep,
                                         press=lambda key: not is_left() and senses.press(key))
        self._thread = threading.Thread(target=copy_context().run, args=(self._keep, stand_in), daemon=True)
        self._thread.start()

    def stop(self) -> bool:
        """End it, and wait until what it was placing has landed: half way it would be in nobody's hands.

        Returns:
            Whether it ended in time. One that did not sends no key after this.
        """
        self._is_over.set()
        if self._thread is None or has_ended(self._thread, self._stopped, LONGEST_LETTING_GO_IN_SECONDS):
            return True

        self._is_left.set()

        return False

    def _keep(self, stand_in: StandIn) -> None:
        try:
            with self._acting():
                stand_in.keep(LONGEST_KEPT_IN_SECONDS, self._is_over.is_set)
        except Exception as error:  # noqa: BLE001 - whoever stops it is told
            self.fault = error
