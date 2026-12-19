from __future__ import annotations

import re
import threading
import weakref
from collections.abc import Callable, Iterator

from .actions import Action
from .snapshot import Snapshot
from .lang import fold

_WORDS = re.compile(r"\w+")
_PLAN = Callable[[], Iterator[Action]]


_SAME = Callable[[str, str], bool]
VERB_EDITS = 2            # letters a misheard verb may be off by and still be the same request


def _is_same(drafted: str, wanted: str, same: _SAME | None) -> bool:
    return drafted == wanted or (same is not None and same(drafted, wanted))


def same_but_the_verb(drafted: str, wanted: str) -> bool:
    """Whether two requests differ only in the first word, which may be heard a letter or two off."""
    a, b = drafted.split(), wanted.split()
    if len(a) < 3 or a[1:] != b[1:]:
        return False
    return _edits(a[0], b[0]) <= VERB_EDITS


def _edits(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def key(text: str) -> str:
    """The words of a request, folded, without punctuation or repeated spaces."""
    return " ".join(_WORDS.findall(fold(text or "")))


class Draft:
    def __init__(self, text: str, lang: str, snap: Snapshot, owner: object | None = None) -> None:
        self.text, self.lang, self.snap, self.owner = text, lang, snap, owner
        self.text_key = key(text)
        self.taken = False
        self._actions: list[Action] = []
        self._generator = None
        self._error: Exception | None = None
        self._done = False
        self._failed = False
        self._abandoned = False
        self._closed = False
        self._stopped = False
        self._lines_finished = False
        self._lines: weakref.ref[_Lines] | None = None
        self._changed = threading.Condition()

    @property
    def is_done(self) -> bool:
        """Whether the plan has ended, for good or with an error."""
        with self._changed:
            return self._done

    @property
    def is_abandoned(self) -> bool:
        """Whether the draft was dropped and must never be used."""
        with self._changed:
            return self._abandoned

    @property
    def is_closed(self) -> bool:
        """Whether the planner's generator has been closed."""
        with self._changed:
            return self._closed

    def is_usable(self) -> bool:
        """Whether this draft can be handed to the session: not abandoned, failed or empty."""
        with self._changed:
            return not self._abandoned and not self._failed and bool(self._actions or not self._done)

    def attach(self, generator: Iterator[Action]) -> None:
        """Keep the planner's generator so it is closed by the thread that drives it."""
        with self._changed:
            self._generator = generator

    def should_stream(self) -> bool:
        """Whether the planner's generator should yield another line."""
        with self._changed:
            return not self._stopped

    def add(self, action: Action) -> bool:
        """Keep one line; False when the draft stopped consuming lines."""
        with self._changed:
            if self._stopped:
                return False
            self._actions.append(action)
            self._changed.notify_all()
            return True

    def finish(self) -> None:
        """The planner finished streaming its plan."""
        with self._changed:
            self._done = True
            self._stopped = True
            self._changed.notify_all()

    def fail(self, error: Exception) -> None:
        """The planner raised: the draft is never used, and a reader is told why."""
        with self._changed:
            self._failed = True
            self._error = error
            self._done = True
            self._stopped = True
            self._changed.notify_all()

    def abandon(self) -> None:
        """Drop the draft; a reader waiting for more lines ends."""
        with self._changed:
            self._abandoned = True
            self._done = True
            self._stopped = True
            self._changed.notify_all()

    def close_generator(self) -> None:
        """Close the planner's generator from the thread that drives it."""
        with self._changed:
            generator = self._generator
            self._generator = None
        try:
            close = getattr(generator, "close", None)
            if close is not None:
                close()
        finally:
            self.mark_closed()

    def mark_closed(self) -> None:
        """Note that the planner's generator is closed."""
        with self._changed:
            self._closed = True
            self._changed.notify_all()

    def _finish_lines(self, cursor: _Lines, is_exhausted: bool) -> None:
        with self._changed:
            if cursor._is_closed:
                return

            cursor._is_closed = True
            current = self._lines() if self._lines is not None else None
            if is_exhausted and current is cursor:
                self._lines_finished = True

            self._stopped = True
            self._changed.notify_all()

    def _take_line(self, cursor: _Lines) -> Action | None:
        """Consume a cursor's next action atomically, waiting while the plan runs."""
        with self._changed:
            while not cursor._is_closed and not self._abandoned:
                if cursor._index < len(self._actions):
                    action = self._actions[cursor._index]
                    cursor._index += 1
                    if action.verb == "done":
                        self._finish_lines(cursor, True)
                    return action
                if self._error is not None:
                    raise self._error
                if self._done or self._stopped or self._closed:
                    break
                self._changed.wait()
            if not cursor._is_closed:
                self._finish_lines(cursor, True)
            return None

    def lines(self) -> Iterator[Action]:
        """The lines as they arrive; at most one active cursor per draft."""
        with self._changed:
            cursor = self._lines() if self._lines is not None else None
            is_finished = self._lines_finished or self._abandoned
            if cursor is not None and (not cursor._is_closed or is_finished):
                return cursor

            cursor = _Lines(self, is_finished)
            self._lines = weakref.ref(cursor)
            return cursor


class _Lines:
    def __init__(self, draft: Draft, is_closed: bool = False) -> None:
        self._draft = draft
        self._index = 0
        self._is_closed = is_closed

    def __iter__(self) -> _Lines:
        return self

    def __next__(self) -> Action:
        action = self._draft._take_line(self)
        if action is None:
            raise StopIteration

        return action

    def close(self) -> None:
        self._draft._finish_lines(self, is_exhausted=False)

    def __del__(self) -> None:
        self.close()


class Drafter:
    def __init__(self, max_calls: int = 3) -> None:
        self.max_calls = max_calls
        self.calls = 0
        self._draft: Draft | None = None
        self._lock = threading.Lock()

    @property
    def current(self) -> Draft | None:
        """The draft this utterance is working on, or None."""
        with self._lock:
            return self._draft

    def ask(self, text: str, lang: str, snap: Snapshot, plan: _PLAN, same: _SAME | None = None,
            owner: object | None = None) -> bool:
        """Start planning these words, unless the same words already are or were planned.
        same: what else counts as the same words (a verb heard a letter off), besides equal ones.
        owner: optional token stored on the new draft so its plan can tell it is still current."""
        wanted = key(text)
        with self._lock:
            current = self._draft
            if current is not None and _is_same(current.text_key, wanted, same):
                return False
            if self.calls >= self.max_calls:
                return False
            if current is not None:
                current.abandon()
            draft = Draft(text, lang, snap, owner)
            self._draft = draft
            self.calls += 1
        threading.Thread(target=self._run, args=(draft, plan), name="draft", daemon=True).start()
        return True

    def is_current(self, owner: object) -> bool:
        """Whether the draft with this owner is the one being worked on and was not abandoned."""
        with self._lock:
            return (draft := self._draft) is not None and draft.owner is owner and not draft.is_abandoned

    def take(self, text: str, same: _SAME | None = None) -> Draft | None:
        """The draft for these words, when it can be used, or None."""
        wanted = key(text)
        with self._lock:
            draft = self._draft
            if draft is None or not _is_same(draft.text_key, wanted, same) or draft.taken or not draft.is_usable():
                return None
            draft.taken = True
            return draft

    def drop(self) -> None:
        """Drop the draft being worked on, and reset the count for the next utterance."""
        with self._lock:
            draft = self._draft
            self._draft = None
            self.calls = 0
        if draft is not None:
            draft.abandon()

    def _run(self, draft: Draft, plan: _PLAN) -> None:
        """Stream one plan into its draft, on this daemon thread."""
        if not draft.should_stream():
            draft.mark_closed()
            return
        try:
            generator = iter(plan())
            draft.attach(generator)
            self._stream(draft, generator)
        except Exception as error:  # noqa: BLE001  a planner failure makes the draft unusable, never the command
            draft.fail(error)
        finally:
            draft.close_generator()

    @staticmethod
    def _next_line(generator: Iterator[Action]) -> Action | None:
        try:
            return next(generator)
        except StopIteration:
            return None

    def _stream(self, draft: Draft, generator: Iterator[Action]) -> None:
        while draft.should_stream():
            action = self._next_line(generator)
            if action is None or not draft.add(action):
                break
            if action.verb == "done":
                break
        draft.finish()