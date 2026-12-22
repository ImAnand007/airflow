from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol

from . import settling
from .actions import Action
from .clipboard_shortcuts import normalized_keys
from .controlwait import ControlReader, Selection, selection
from .longtask import signature
from .screencache import QUIET, SLEEP_STEP_S

if TYPE_CHECKING:
    from .longtask import Budget
    from .progress.tracker import Progress
    from .snapshot import Snapshot


def _never_stopped() -> bool:
    return False


NAVIGATION_VERBS = frozenset((
    "open_app", "open_url", "open_path", "back", "forward", "tab", "open", "menu", "window",
))
APP_SWITCH_KEYS = frozenset(normalized_keys(key) for key in (
    "cmd+tab", "cmd+shift+tab", "cmd+`", "cmd+space", "cmd+h", "cmd+q", "cmd+m",
))


class Watch(Protocol):
    alive: bool

    def settle(self, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
               sleep: Callable[[float], None]) -> str: ...


class Notification(Protocol):
    alive: bool

    def changed_since(self, mark: int) -> bool: ...


class Reader(Protocol):
    def pump(self, seconds: float) -> None: ...


def is_same_app_change(action: Action, snapshot: Snapshot | None = None, *,
                       is_browser: bool = False) -> bool:
    """Return whether an action changes its app's screen without navigating or switching apps."""
    if is_browser or action.verb in NAVIGATION_VERBS:
        return False
    if snapshot is not None and (snapshot.dialog or snapshot.context_menu or snapshot.scope):
        return False
    if action.verb != "key":
        return True

    return normalized_keys(action.text or "") not in APP_SWITCH_KEYS


@dataclass
class RoundState:
    host_action_ran: bool = False
    read_only_replan: bool = False
    idle_wait: bool = False
    quiet_watch: tuple[Watch, int] | None = None
    can_wait_for_quiet: bool = True
    selection: Selection | None = None
    read_back: bool = False
    signature_before: int | None = None
    before: Snapshot | None = None
    saw_effect: bool = False
    is_still: bool = False

    def record_action(self, action: Action, watch: tuple[Watch, int] | None,
                      *, is_browser: bool, snapshot: Snapshot | None = None,
                      is_direct: bool = True, read_back: bool = False) -> None:
        """Record a host action and whether its app watch may end the settle wait early.

        Only a direct action, one with no fallback and no risk, may: its effect still counts once it was seen.
        """
        self.before, self.selection = snapshot, None
        direct = snapshot if is_direct else None
        first_action = not self.host_action_ran
        safe = direct is not None and is_same_app_change(action, direct, is_browser=is_browser)
        verified = read_back and safe
        if first_action and watch is None and not is_browser and direct and not verified:
            self.selection = selection(action, direct)

        self.host_action_ran = True
        self.quiet_watch = watch
        self.read_back = verified if first_action else self.read_back and verified
        self.signature_before = signature(direct) if direct is not None else None
        eligible = watch is not None and safe
        self.can_wait_for_quiet = self.can_wait_for_quiet and eligible

    def begin_wait(self, now: Snapshot, awaits_others: bool) -> Snapshot | None:
        """Note whether this read shows what the last action did, and return it when that is all the wait is for."""
        self.saw_effect = self.before is not None and settling.shows_effect(self.before, now)

        return now if self.saw_effect and not awaits_others else None


class ReplanWait:
    def __init__(self, settle_s: float, waits: Mapping[str, object],
                 clock: Callable[[], float] = time.monotonic) -> None:
        """Keep the settle budget, the watch waits and whether an earlier effect is unsettled."""
        self.settle_s = settle_s
        self.clock = clock
        self.quiet_s = float(waits.get("quiet_s", 0.08))
        self.waits = settling.waits_for(waits, settle_s)
        self.unsettled_effect = False
        self._checks: list[float] = []
        self._notice: tuple[Notification, int] | None = None

    def confirm(self, reader: Reader, progress: Progress, snapshot: Snapshot,
                seconds: float, stopped: Callable[[], bool], budget: Budget) -> bool:
        """Split one allowed wait into a quick read and a final read, waking once on an event."""
        if not self._checks and (budget.waits or not budget.can_wait()):
            return False
        if not progress.confirm_target(snapshot, retry=bool(self._checks)):
            self._clear_checks()
            return False

        if not self._checks:
            allowance = budget.wait() or 0.0
            self._checks.append(min(seconds, allowance))
            if allowance > seconds:
                self._checks.append(allowance - seconds)
            self._notice = _notification(progress, snapshot)

        interval = self._checks.pop(0)
        remaining = _until_notice(reader, self._notice, interval, stopped)
        if remaining > 0:
            self._notice = None
            self._checks.insert(0, remaining)

        return True

    def _clear_checks(self) -> None:
        self._checks.clear()
        self._notice = None

    def finish_round(self, reader: ControlReader, state: RoundState, *, cloud: bool,
                     stopped: Callable[[], bool] | None = None,
                     read_window: Callable[[], Snapshot] | None = None) -> float:
        """Wait for the next read, skipping or shortening it only when that is safe."""
        self._clear_checks()
        if not cloud:
            _, spent = self._settle_action(reader, state, read_window, stopped or _never_stopped)
            self.unsettled_effect = False
            return spent

        if state.saw_effect and state.is_still:
            self.unsettled_effect = True
            return 0.0

        if state.selection and stopped is not None and not state.read_back:
            started = self.clock()
            state.selection.wait(reader, self.settle_s, self.quiet_s, stopped)
            self.unsettled_effect = True
            return max(0.0, self.clock() - started)

        if state.host_action_ran:
            settled, spent = self._settle_action(reader, state, read_window, stopped or _never_stopped)
            self.unsettled_effect = not settled
            return spent

        if state.idle_wait:
            # The planner's own wait already gave the screen the settle time: it is not added
            # again, and an unsettled effect from an earlier action is left for the next read.
            return 0.0

        if state.read_only_replan and not self.unsettled_effect:
            return 0.0

        if stopped is not None and stopped():
            return 0.0

        self.unsettled_effect = False
        return self._pump(reader, self.settle_s)

    def _pump(self, reader: Reader, seconds: float) -> float:
        started = self.clock()
        reader.pump(seconds)
        return max(seconds, self.clock() - started)

    def _settle_action(self, reader: Reader, state: RoundState, read_window: Callable[[], Snapshot] | None,
                       stopped: Callable[[], bool]) -> tuple[bool, float]:
        if state.read_back:
            return True, 0.0
        if stopped():
            return False, 0.0

        spent = 0.0
        if state.can_wait_for_quiet and state.quiet_watch is not None:
            said, spent = settling.wait_for_quiet(state.quiet_watch, self.waits, reader.pump, stopped, self.clock)
            if said == QUIET and not stopped():
                return True, spent
            if stopped():
                return False, spent

        remaining = max(0.0, self.settle_s - spent)
        polled = self._poll_signature(reader, state, read_window, stopped, remaining=remaining)

        return False, spent + polled

    def _poll_signature(self, reader: Reader, state: RoundState, read_window: Callable[[], Snapshot] | None,
                        stopped: Callable[[], bool], *, remaining: float) -> float:
        if stopped():
            return 0.0
        if read_window is None or state.signature_before is None or remaining <= 0:
            return self._pump(reader, max(0.0, remaining))

        waits = replace(self.waits, maximum_s=remaining)
        spent, _ = settling.settle_until_stable(read_window, state.signature_before, waits,
                                                clock=self.clock, pump=reader.pump, stopped=stopped)

        return spent


def _notification(progress: Progress, snapshot: Snapshot) -> tuple[Notification, int] | None:
    seen = progress.report.seen
    if not seen:
        return None

    watch, mark = seen[1]
    if not callable(getattr(watch, "changed_since", None)) or getattr(watch, "pid", None) != snapshot.app.get("pid"):
        return None

    return watch, mark


def _until_notice(reader: Reader, notice: tuple[Notification, int] | None, remaining: float,
                  stopped: Callable[[], bool]) -> float:
    while remaining > 0 and not stopped():
        if notice and _changed(*notice):
            return remaining

        step = min(SLEEP_STEP_S, remaining)
        reader.pump(step)
        remaining -= step

    return 0.0


def _changed(watch: Notification, mark: int) -> bool:
    try:
        return watch.alive and watch.changed_since(mark)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        return False
