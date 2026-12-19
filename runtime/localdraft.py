from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from .actions import Action
from .snapshot import Snapshot
from .fast import BRAIN, Router, Step
from .lang import fold
from . import target as command_target

if TYPE_CHECKING:
    from action.trigger import Trigger
    from .executor import Executor
    from .session import Report, Session


FocusedWindow = tuple[object | None, int | None]


class Watch(Protocol):
    pid: int
    alive: bool

    def has_reported(self, mark: int) -> bool: ...

    def changed_since(self, mark: int) -> bool: ...


@dataclass(frozen=True)
class PreRead:
    watch: Watch | None
    mark: int
    actions_before: int
    pid: int
    window: object | None
    window_number: int | None


def record(snapshot: Snapshot | None, heard: tuple[Watch, int] | None, actions_before: int,
           front_windows: tuple[FocusedWindow, FocusedWindow]) -> PreRead:
    """Keep what tells the read taken when speech began is still the screen in front: the watch of
    the app in front and its mark, the count of Freefall's actions, and the window that was focused.

    Args:
        snapshot: The read taken when speech began, or None when it could not be read.
        heard: (the front app's watch, its mark) taken before that read, or None.
        actions_before: How many times Freefall had acted before that read.
        front_windows: ((the focused window, its number) just before that read, the same just
            after it): when the two differ the focus moved while the screen was being read.

    Returns:
        The record a later check compares the screen in front against.
    """
    watch, mark = heard if heard is not None else (None, 0)
    pid = int((snapshot.app or {}).get("pid") or 0) if snapshot is not None else 0
    if watch is not None and getattr(watch, "pid", None) != pid:
        watch = None                    # a watch that is not this app's cannot vouch for this read

    window, number = _window_read_here(front_windows) if pid else (None, None)
    return PreRead(watch, mark, actions_before, pid, window, number)


def _window_read_here(front_windows: tuple[FocusedWindow, FocusedWindow]) -> FocusedWindow:
    """The window the read belongs to, or nothing when the focus moved while it was read."""
    before, after = front_windows
    return after if _same_window(before, after) else (None, None)


def _same_window(one: FocusedWindow, other: FocusedWindow) -> bool:
    """Whether two (window, number) pairs name the same window: by the number the window manager
    gives it, else by the element the app gives; anything unknown counts as not."""
    one_window, one_number = one
    other_window, other_number = other
    if one_window is None or other_window is None:
        return False
    if one_number is not None and other_number is not None:
        return one_number == other_number
    return one_window == other_window


def stands(pre_read: PreRead | None, reader, actions_now: int) -> bool:
    """Whether the read taken when speech began still shows the screen that is in front now.

    It is the same app and the same focused window (by the number the window manager gives it,
    else by the element the app gives, never by the title), its watch is the one of that same app,
    alive, has reported something before and nothing since, and Freefall has not acted. Anything
    unknown counts as not.
    """
    if pre_read is None or pre_read.watch is None:
        return False
    if not pre_read.watch.has_reported(pre_read.mark):
        return False
    if pre_read.watch.pid != pre_read.pid:
        return False
    if pre_read.watch.changed_since(pre_read.mark) or actions_now != pre_read.actions_before:
        return False

    try:
        front = reader.front() or {}
        if int(front.get("pid") or 0) != pre_read.pid:
            return False
        window, number = command_target.window_of(reader, pre_read.pid)
    except Exception:  # noqa: BLE001  an app that cannot be asked is not the one the draft was made on
        return False

    if window is None:
        return False
    if pre_read.window_number is not None and number is not None:
        return number == pre_read.window_number
    return window == pre_read.window


@dataclass(frozen=True)
class LocalDraft:
    text: str
    language: str
    lines: tuple[Action, ...]


@dataclass(frozen=True)
class PartialTranscript:
    steps: list[Step]
    text: str
    language: str
    fresh: bool
    previous: dict[int, str]


class Host(Protocol):
    pre_snap: Snapshot | None
    submitted: int
    fired: dict[int, str]
    brain_reports: list[Report]
    cloud: Session | None
    router: Router
    trigger: Trigger | None
    ex: Executor
    refused: bool
    halted: str

    def _pre_read_stands(self) -> bool: ...

    def _draft_settings(self) -> dict: ...

    def _private_front(self) -> bool: ...

    def _point_shape(self, step: Step, language: str) -> str | None: ...

    def _only_by_sight(self, step: Step, snapshot: Snapshot | None) -> bool: ...

    def _clause_forbid(self, step: Step) -> tuple: ...

    def _ask_selector(self, step: Step, language: str, generation: int) -> list[Action] | None: ...


class LocalDrafts:
    def __init__(self, host: Host) -> None:
        self._host = host
        self._lock = threading.Condition()
        self._inference = threading.Lock()   # one question at a time, never on the listening thread
        self._kept: dict[str, LocalDraft] = {}
        self._asked: set[str] = set()
        self._running = 0
        self.asks = 0
        self._generation = 0

    def reset(self) -> None:
        """Forget this utterance's questions and the answers kept from them. A question still
        running is not cancelled: its answer is dropped because its generation is no longer the
        current one."""
        with self._lock:
            self._kept, self._asked, self.asks = {}, set(), 0
            self._generation += 1

    def consider(self, partial: PartialTranscript) -> None:
        """Hand the last clause to the local selector on a thread of its own, once per distinct
        clause, when the partial is whole and two fresh decodes agree on it, and keep its answer
        when the session would run it. The listening thread is never held for the inference:
        nothing runs here, and an answer finished before the end of the sentence is reused."""
        settings = self._host._draft_settings()
        if not settings.get("local", False) or self._host.trigger is None:
            return

        step = self._clause(partial)
        if step is None:
            return

        key = fold(step.text)
        with self._lock:
            if key in self._asked or self.asks >= int(settings.get("local_most", 2)):
                return
            self._asked.add(key)
            self.asks += 1
            generation = self._generation
            self._running += 1
        threading.Thread(target=self._resolve, args=(step, partial.language, key, generation),
                         name="freefall-draft", daemon=True).start()

    def _resolve(self, step: Step, language: str, key: str, generation: int) -> None:
        """Keep the selector's answer when the clause is still the one wanted: a question left
        behind by an utterance that was reset, a stop or a place gone private is dropped."""
        try:
            self._ask_and_keep(step, language, key, generation)
        finally:
            with self._lock:
                self._running -= 1
                self._lock.notify_all()

    def _ask_and_keep(self, step: Step, language: str, key: str, generation: int) -> None:
        if not self.is_current(generation):
            return
        with self._inference:
            if not self.is_current(generation):
                return
            lines = self._host._ask_selector(step, language, generation)
        if (lines is None or not self.is_current(generation) or not self._still_wanted()
                or not self._would_run(step, lines)):
            return
        self._keep(key, step, language, lines, generation)

    def settle(self, seconds: float = 2.0) -> bool:
        """Wait until no question asked while speaking is still being resolved."""
        with self._lock:
            return self._lock.wait_for(lambda: self._running == 0, seconds)

    def _keep(self, key: str, step: Step, language: str, lines: list[Action], generation: int) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._kept[key] = LocalDraft(step.text, language, tuple(lines))

    def is_current(self, generation: int) -> bool:
        """Whether `generation` is still the current utterance's draft generation."""
        with self._lock:
            return generation == self._generation

    def _still_wanted(self) -> bool:
        """Whether a question asked while speaking is still the one wanted: not stopped and not on
        a place that has just become the person's own."""
        host = self._host
        return not host.ex.stop.is_set() and not host._private_front()

    def usable(self, step: Step, language: str) -> LocalDraft | None:
        """The answer kept for this clause, when it is asked about with the very words and the
        language the selector was asked with, the request is not stopped or on a private place,
        and the read is still the screen in front."""
        host = self._host
        if host.refused or host.halted or host.ex.stop.is_set() or host._private_front():
            return None
        if not host._pre_read_stands():
            return None

        with self._lock:
            draft = self._kept.get(fold(step.text))
        if draft is None or draft.text != step.text or draft.language != language:
            return None

        return draft

    def _clause(self, partial: PartialTranscript) -> Step | None:
        """The last clause, when this partial asks the local selector about it, or None. Only the
        last clause; only when the rules leave it to the selector, it is not part of a task, a clause
        that can only be seen nor a private place; and only when two fresh decodes agree on it."""
        host = self._host
        if not partial.fresh or not partial.steps:
            return None
        if host.pre_snap is None or host.submitted or host.fired or host.brain_reports:
            return None

        step = partial.steps[-1]
        if step.status != BRAIN or step.repeat or partial.previous.get(step.index) != fold(step.text):
            return None
        if not host.trigger.act_now(partial.text, partial.language):
            return None
        if host._private_front():
            return None                       # a place that is the person's own is never asked about speculatively
        if host._point_shape(step, partial.language) is not None:
            return None
        if host.cloud is not None and (host.router.task_like(step.text, partial.language)
                                       or host.router.is_task(partial.steps, partial.text, partial.language)):
            return None
        if host._only_by_sight(step, host.pre_snap) or not host._pre_read_stands():
            return None

        from .session import should_read_pixels
        if should_read_pixels(host.pre_snap, False, host.ex.dry_run):
            return None    # the session reads the window's pixels: it would show the selector more
        return step

    def _would_run(self, step: Step, lines: list[Action]) -> bool:
        """Whether the session would run this answer: no line is `wait` and none a verb the clause
        may not use. An empty answer is a clean decision to do nothing."""
        if any(action.verb == "wait" for action in lines):
            return False

        forbid, permit = self._host._clause_forbid(step)
        return not any(action.verb in forbid and not (permit is not None and permit(action)) for action in lines)
