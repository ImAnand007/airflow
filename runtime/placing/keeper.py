from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import copy_context
from dataclasses import replace

from .limits import LONGEST_KEPT_IN_SECONDS
from .standin import StandIn


class Keeper:
    def __init__(self, acting: Callable[[], AbstractContextManager[object]]) -> None:
        """Place what no line comes in time for, on a thread, until the next line comes.

        Args:
            acting: What an action of the agent runs in, so that the person who takes over is noticed.
        """
        self._acting = acting
        self._is_over = threading.Event()
        self._thread: threading.Thread | None = None
        self.fault: Exception | None = None      # what ended it by itself, which nobody else would hear of

    def start(self, stand_in: StandIn) -> None:
        """Go on from where it is; its placer is this one's alone until `stop` returns."""
        stand_in.placer.senses = replace(stand_in.placer.senses, rest=time.sleep)
        self._thread = threading.Thread(target=copy_context().run, args=(self._keep, stand_in), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """End it, and wait until what it was placing has landed: half way it would be in nobody's hands."""
        self._is_over.set()
        if self._thread is not None:
            self._thread.join()

    def _keep(self, stand_in: StandIn) -> None:
        try:
            with self._acting():
                stand_in.keep(LONGEST_KEPT_IN_SECONDS, self._is_over.is_set)
        except Exception as error:  # noqa: BLE001 - whoever stops it is told
            self.fault = error
