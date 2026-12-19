from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterator

from .actions import Action
from .axtree import Snapshot
from .lang import fold

_WORDS = re.compile(r"\w+")
_PLAN = Callable[[], Iterator[Action]]


_SAME = Callable[[str, str], bool]
VERB_EDITS = 2            # letters a misheard verb may be off by and still be the same request


def _is_same(drafted: str, wanted: str, same: _SAME | None) -> bool:
    return drafted == wanted or (same is not None and same(drafted, wanted))


def same_but_the_verb(drafted: str, wanted: str) -> bool:
    """Whether two requests differ only in a first word heard a letter or two off ("afreta el
    triángulo verde", "apreta el triángulo verde"): the speech model settles the verb last, and
    what was planned for the one is the plan for the other. A first word that is another word
    ("borrá", "apretá") is another request."""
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
    def __init__(self, text: str, lang: str, snap: Snapshot) -> None:
        self.text, self.lang, self.snap = text, lang, snap
        self.text_key = key(text)
        self.taken = False
        self._actions: list[Action] = []
        self._generator = None
        self._done = False
        self._failed = False
        self._error: Exception | None = None
        self._abandoned = False
        self._closed = False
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
        """Keep the planner's generator so dropping the draft can end its stream."""
        with self._changed:
            self._generator = generator
            abandoned = self._abandoned
        if abandoned:
            self.close_generator()

    def add(self, action: Action) -> bool:
        """Keep one line; False when the draft was abandoned while it was arriving."""
        with self._changed:
            if self._abandoned:
                return False
            self._actions.append(action)
            self._changed.notify_all()
            return True

    def finish(self) -> None:
        """The planner finished streaming its plan."""
        with self._changed:
            self._done = True
            self._changed.notify_all()

    def fail(self, error: Exception) -> None:
        """The planner raised: the draft is never used, and a reader is told why."""
        with self._changed:
            self._failed = True
            self._error = error
            self._done = True
            self._changed.notify_all()

    def abandon(self) -> None:
        """Drop the draft and close its stream; a reader waiting for more lines ends."""
        with self._changed:
            self._abandoned = True
            self._done = True
            self._changed.notify_all()
        self.close_generator()

    def close_generator(self) -> None:
        """Close the planner's generator; it may be running in the drafter's thread."""
        with self._changed:
            generator = self._generator
        if generator is None:
            return
        close = getattr(generator, "close", None)
        if close is None:
            self.mark_closed()
            return
        try:
            close()
        except ValueError:
            return                          # executing right now: the drafter closes it when next() returns
        self.mark_closed()

    def mark_closed(self) -> None:
        """Note that the planner's generator is closed."""
        with self._changed:
            self._closed = True
            self._changed.notify_all()

    def lines(self) -> Iterator[Action]:
        """The lines as they arrive; blocks for the rest of a plan still streaming."""
        index = 0
        while True:
            with self._changed:
                while index >= len(self._actions) and not self._done:
                    self._changed.wait()
                if index >= len(self._actions):
                    if self._error is not None:
                        raise self._error
                    return
                action = self._actions[index]
                index += 1
            yield action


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

    def ask(self, text: str, lang: str, snap: Snapshot, plan: _PLAN, same: _SAME | None = None) -> bool:
        """Start planning these words, unless the same words already are or were planned.
        same: what else counts as the same words (a verb heard a letter off), besides equal ones."""
        wanted = key(text)
        with self._lock:
            current = self._draft
            if current is not None and _is_same(current.text_key, wanted, same):
                return False
            if self.calls >= self.max_calls:
                return False
            if current is not None:
                current.abandon()
            draft = Draft(text, lang, snap)
            self._draft = draft
            self.calls += 1
        threading.Thread(target=self._run, args=(draft, plan), name="draft", daemon=True).start()
        return True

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
            draft, self._draft = self._draft, None
            self.calls = 0
        if draft is not None:
            draft.abandon()

    def _run(self, draft: Draft, plan: _PLAN) -> None:
        """Stream one plan into its draft, on this daemon thread."""
        if draft.is_abandoned:
            draft.mark_closed()
            return
        try:
            generator = iter(plan())
            draft.attach(generator)
            while not draft.is_abandoned:
                try:
                    action = next(generator)
                except StopIteration:
                    draft.finish()
                    return
                if not draft.add(action):
                    return
        except Exception as error:  # noqa: BLE001  a planner failure makes the draft unusable, never the command
            draft.fail(error)
        finally:
            draft.close_generator()