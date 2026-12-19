from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..snapshot import Snapshot
from ..pointer import PointerRecorder
from .clauses import ClauseRouter, deictic_clauses
from .heard import heard_from, tokens_of
from .lines import lines_for
from .locate import pointing_windows
from .ontop import OnTop
from .schema import DeicticClause, Dwelled, Heard, Pointed, Sentence, Window
from .settings import is_enabled
from .under import dwelled_element

if TYPE_CHECKING:
    from transcription.base import Update


class Pointing:
    def __init__(self, recorder: PointerRecorder | None, router: ClauseRouter,
                 enabled: Callable[[], bool] = is_enabled, on_top: OnTop | None = None):
        self.recorder = recorder
        self.router = router
        self.enabled = enabled
        self.on_top = on_top
        self._recording = False
        self._heard: Heard | None = None
        self._last_sequence = 0
        self._searched_from = 0
        self._origin_in_seconds: float | None = None

    def begin(self, origin_in_seconds: float | None = None) -> None:
        """Speech started: read the pointer until `end`, when pointing is on in the settings.

        Args:
            origin_in_seconds: when the first audio of the sentence's stream was captured, on the
                pointer's clock; None when the audio source does not say.
        """
        self._forget()
        if self.recorder is None or not self.enabled():
            return
        self._recording = True
        self._origin_in_seconds = origin_in_seconds
        self.recorder.start()

    def hear(self, update: Update) -> None:
        """Keep the words of a new decode with their times, while the pointer is being read."""
        if not self._recording or (update.seq and update.seq == self._last_sequence):
            return
        self._last_sequence = update.seq
        self._heard = heard_from(update, self.recorder.clock(), self._origin_in_seconds)

    def end(self) -> None:
        """The sentence is over: stop reading the pointer and keep nothing of it."""
        if self.recorder is not None:
            self.recorder.stop()
        self._forget()

    def resolve(self, text: str, lang: str, screen: Callable[[], Snapshot]) -> Pointed | None:
        """The action lines for a sentence whose every clause points at something ("copiá esto y
        pegalo acá"), each word resolved to the element the pointer stayed on while it was said.
        None when a clause does not point, a word was not heard, or the pointer was on nothing:
        the sentence then goes the usual way. A clause acted on while the user is still speaking
        waits for the pointer to be read past the margin after its word, a few tenths of a second.
        `screen` is read only when there is something to resolve."""
        if not self._recording or self._heard is None or not len(self.recorder.trail):
            return None
        if not self.recorder.is_pointing():
            return None                       # a pointer left where it was is not pointing at anything

        code = self.router.language(text, lang)
        clauses = deictic_clauses(text, code, self.router)
        if clauses is None:
            return None

        located = pointing_windows(self._heard, Sentence(tokens_of(text), tuple(clauses)), self._searched_from)
        if located is None:
            return None

        self._searched_from = located.searched_to
        self.recorder.wait_until(max(window.around.end_in_seconds for window in located.windows))
        if not all(self.recorder.is_pointing(window.around.end_in_seconds) for window in located.windows):
            return None

        snapshot = screen()
        lines = self._lines(clauses, located.windows, snapshot)
        if lines is None:
            return None

        return Pointed(lines, len(clauses), self._heard.is_exact, snapshot)

    def _lines(self, clauses: list[DeicticClause], windows: tuple[Window, ...],
               snapshot: Snapshot) -> tuple[str, ...] | None:
        """Each clause's lines on the element the pointer stayed on in its window; None as soon
        as one clause points at nothing that can take what it asks."""
        lines: list[str] = []
        for clause, window in zip(clauses, windows):
            samples = self.recorder.trail.between(window.around.start_in_seconds, window.around.end_in_seconds)
            dwelled = dwelled_element(samples, window, snapshot)
            if dwelled is None or not self._is_on_top(snapshot, dwelled):
                return None
            found = lines_for(clause.deed, dwelled.element, (dwelled.x, dwelled.y))
            if found is None:
                return None
            lines.extend(found)
        return tuple(lines)

    def _is_on_top(self, snapshot: Snapshot, dwelled: Dwelled) -> bool:
        """Whether nothing covers the element where the pointer stayed on it; with no hit-test
        (a replay of recorded cases) the frames alone decide."""
        return self.on_top is None or self.on_top.is_on_top(snapshot, dwelled.element, dwelled.x, dwelled.y)

    def _forget(self) -> None:
        self._recording = False
        self._origin_in_seconds = None
        self._heard = None
        self._last_sequence = 0
        self._searched_from = 0
