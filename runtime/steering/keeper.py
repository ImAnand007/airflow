from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import copy_context
from dataclasses import replace

from .enums import Outcome
from .limits import LONGEST_KEPT_IN_SECONDS
from .pilot import Pilot


class Keeper:
    def __init__(self, acting: Callable[[], AbstractContextManager[object]]) -> None:
        """Keep a mover off what is in its way, on a thread, until the next line comes.

        Args:
            acting: What an action of the agent runs in, so that the person who takes over is noticed.
        """
        self._acting = acting
        self._is_over = threading.Event()
        self._thread: threading.Thread | None = None
        self.fault: Exception | None = None      # what ended it by itself, which nobody else would hear of

    @property
    def is_running(self) -> bool:
        """Whether it still looks at the mover."""
        return self._thread is not None and self._thread.is_alive()

    def start(self, pilot: Pilot) -> None:
        """Go on with a pilot from where it is; it is this one's alone until `stop` returns."""
        senses = pilot.senses

        def halted() -> Outcome | None:
            return Outcome.STOPPED if self._is_over.is_set() else senses.halted()

        pilot.senses = replace(senses, halted=halted, rest=time.sleep)
        self._thread = threading.Thread(target=copy_context().run, args=(self._keep, pilot), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """End it, and wait until its last look or key is over."""
        self._is_over.set()
        if self._thread is not None:
            self._thread.join()

    def _keep(self, pilot: Pilot) -> None:
        try:
            with self._acting():
                pilot.keep(LONGEST_KEPT_IN_SECONDS)
        except Exception as error:  # noqa: BLE001 - whoever stops it is told
            self.fault = error
