from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Protocol

from ..intelligence.outcomes import Outcome, record
from ..metrics import Event
from .summary import command

if TYPE_CHECKING:
    from ..live import LiveReport


class Recorder(Protocol):
    def record(self, event: Event) -> bool:
        """Persist a usage observation when enabled."""
        ...


class Measurement:
    def __init__(self, store: Recorder) -> None:
        self._store = store
        self._lock = Lock()
        self._writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="freefall-usage")
        self._closed = False
        self.begin()

    def begin(self) -> None:
        """Reset routing for the new command, before any speculative call."""
        with self._lock:
            self._route = "rules"
            self._finished = False

    def sent(self) -> None:
        """Count cloud access at dispatch, even if its response arrives in a later command."""
        with self._lock:
            self._route = "cloud"

    def model(self, event: Event) -> None:
        """Write one model observation without waiting for disk on a decode thread."""
        with self._lock:
            if event.kind == "model" and event.provider == "local" and self._route == "rules":
                self._route = "local"
            self._submit(event)

    def route(self, path: Path, outcome: Outcome) -> None:
        """Queue verification behind the model event that initializes usage storage."""
        with self._lock:
            if not self._closed:
                self._writer.submit(record, path, outcome)

    def finish(self, report: LiveReport, stopped: bool) -> None:
        """Record a single summary without passing any command content to the writer."""
        with self._lock:
            if self._finished:
                return
            self._finished = True
            self._submit(command(report, self._route, stopped))

    def cancel(self, requested: bool, actions: int) -> None:
        """Include abandoned requests, excluding empty taps and silence."""
        with self._lock:
            if self._finished or not (requested or actions or self._route != "rules"):
                return
            self._finished = True
            self._submit(Event(kind="command", provider=self._route, actions=actions, outcome="cancelled"))

    def close(self) -> None:
        """Flush queued observations when the service is retired."""
        with self._lock:
            self._closed = True
        self._writer.shutdown(wait=True)

    def _submit(self, event: Event) -> None:
        if not self._closed:
            self._writer.submit(self._store.record, event)
