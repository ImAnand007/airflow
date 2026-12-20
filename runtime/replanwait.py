from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from .actions import Action
from .screencache import QUIET, SLEEP_STEP_S

if TYPE_CHECKING:
    from .progress.tracker import Progress
    from .snapshot import Snapshot

NAVIGATION_VERBS = frozenset((
    "open_app", "open_url", "open_path", "back", "forward", "tab", "open", "menu", "window",
))
APP_SWITCH_KEYS = frozenset((
    "cmd+tab", "command+tab", "cmd+shift+tab", "command+shift+tab", "cmd+`", "command+`",
    "cmd+space", "command+space", "cmd+h", "command+h", "cmd+q", "command+q", "cmd+m", "command+m",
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


def is_same_app_change(action: Action) -> bool:
    """Return whether an action changes its app's screen without navigating or switching apps."""
    if action.verb in NAVIGATION_VERBS:
        return False

    if action.verb != "key":
        return True

    combo = (action.text or "").strip().lower().replace(" ", "")

    return combo not in APP_SWITCH_KEYS


@dataclass
class RoundState:
    host_action_ran: bool = False
    read_only_replan: bool = False
    idle_wait: bool = False
    quiet_watch: tuple[Watch, int] | None = None
    can_wait_for_quiet: bool = True

    def record_action(self, action: Action, watch: tuple[Watch, int] | None,
                      *, is_browser: bool, requires_proof: bool) -> None:
        """Record a host action and whether its app watch may end the settle wait early."""
        self.host_action_ran = True
        self.quiet_watch = watch
        eligible = (
            watch is not None
            and not requires_proof
            and not is_browser
            and is_same_app_change(action)
        )
        self.can_wait_for_quiet = self.can_wait_for_quiet and eligible


class ReplanWait:
    def __init__(self, settle_s: float, waits: Mapping[str, object]) -> None:
        """Keep the settle budget, the watch waits and whether an earlier effect is unsettled."""
        self.settle_s = settle_s
        self.first_s = float(waits.get("first_s", 0.3))
        self.quiet_s = float(waits.get("quiet_s", 0.08))
        self.unsettled_effect = False
        self._remaining = 0.0

    def confirm(self, reader: Reader, progress: Progress, snapshot: Snapshot,
                seconds: float, stopped: Callable[[], bool]) -> bool:
        """Wake once on an app event and preserve the remaining wait if the target is unchanged."""
        remaining, self._remaining = self._remaining, 0.0
        if not progress.confirm_target(snapshot, after_notice=remaining > 0):
            return False

        seen = progress.report.seen
        if remaining or not seen:
            reader.pump(remaining or seconds)
            return True

        watch, mark = seen[1]
        changed = getattr(watch, "changed_since", None)
        if not callable(changed) or getattr(watch, "pid", None) != snapshot.app.get("pid"):
            reader.pump(seconds)
            return True

        self._remaining = _until_notice(reader, watch, mark, seconds, stopped)
        return True

    def finish_round(self, reader: Reader, state: RoundState, *, cloud: bool,
                     research_rejected: bool) -> None:
        """Wait for the next read, skipping or shortening it only when that is safe."""
        self._remaining = 0.0
        if not cloud:
            reader.pump(self.settle_s)
            self.unsettled_effect = False
            return

        if state.host_action_ran:
            self.unsettled_effect = not self._settle_action(reader, state)
            return

        if state.idle_wait:
            # The planner's own wait already gave the screen the settle time: it is not added
            # again, and an unsettled effect from an earlier action is left for the next read.
            return

        if (state.read_only_replan or research_rejected) and not self.unsettled_effect:
            return

        reader.pump(self.settle_s)
        self.unsettled_effect = False

    def _settle_action(self, reader: Reader, state: RoundState) -> bool:
        if not state.can_wait_for_quiet or state.quiet_watch is None:
            reader.pump(self.settle_s)
            return False

        watch, mark = state.quiet_watch
        if not getattr(watch, "alive", False):
            reader.pump(self.settle_s)
            return False

        said, spent = self._wait_for_quiet(reader, watch, mark)
        if said == QUIET:
            return True

        remaining = max(0.0, self.settle_s - spent)
        if remaining > 0:
            reader.pump(remaining)
        return False

    def _wait_for_quiet(self, reader: Reader, watch: Watch, mark: int) -> tuple[str, float]:
        spent = 0.0

        def sleep(seconds: float) -> None:
            nonlocal spent
            if seconds <= 0:
                return
            spent += seconds
            reader.pump(seconds)

        try:
            said = watch.settle(mark, first_s=min(self.first_s, self.settle_s), quiet_s=self.quiet_s,
                                timeout_s=self.settle_s, sleep=sleep)
        except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
            said = ""

        return str(said), spent


def _until_notice(reader: Reader, watch: Notification, mark: int, remaining: float,
                  stopped: Callable[[], bool]) -> float:
    while remaining > 0 and not stopped():
        try:
            if not watch.alive:
                break
            if watch.changed_since(mark):
                return remaining
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            break

        step = min(SLEEP_STEP_S, remaining)
        reader.pump(step)
        remaining -= step

    if remaining > 0 and not stopped():
        reader.pump(remaining)

    return 0.0
