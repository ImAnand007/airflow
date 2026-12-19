from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from benchmark.background.limits import SAMPLE_INTERVAL_IN_SECONDS
from benchmark.background.schema import (Activation, AppSighting, Point, Reading, Sample, Timeline, UserSwitch,
                                         Watched, WindowSighting)

USER = AppSighting(100, "org.example.user")
TARGET = AppSighting(200, "com.apple.TextEdit", "/System/Applications/TextEdit.app")
OTHER = AppSighting(300, "com.example.other")
WINDOWS = {app.pid: WindowSighting(app.pid, app.pid + 1, f"window of {app.bundle_id}") for app in (USER, TARGET, OTHER)}
SECOND_USER_WINDOW = WindowSighting(USER.pid, 999, "another window of the user's app")
REST = (500.0, 400.0)
WATCHED = Watched(USER.pid, TARGET.pid)


def reading(front: AppSighting | None = USER, pointer: Point | None = REST,
            key: WindowSighting | None = None, focused: WindowSighting | None = None) -> Reading:
    """One reading: the front app with its own window focused and on top, unless told otherwise."""
    if front is None:
        return Reading(None, None, key, pointer)
    return Reading(front, focused or WINDOWS[front.pid], key or WINDOWS[front.pid], pointer)


def at_sample(index: float) -> float:
    """The time of a sample index on the witness's 20 ms schedule (a fraction lands between two samples)."""
    return round(index * SAMPLE_INTERVAL_IN_SECONDS, 6)


@dataclass(frozen=True)
class Script:
    """A scripted watch: a reading per sample, activations and declared switches at sample indexes."""

    readings: tuple[Reading, ...]
    activations: tuple[tuple[float, AppSighting], ...] = ()
    switches: tuple[tuple[float, int], ...] = ()
    has_activation_history: bool = True

    def timeline(self, watched: Watched = WATCHED) -> Timeline:
        """The script as the timeline the judge reads, on the 20 ms schedule."""
        samples = tuple(Sample(at_sample(index), each) for index, each in enumerate(self.readings))
        activations = tuple(Activation(at_sample(index), app) for index, app in self.activations)
        switches = tuple(UserSwitch(at_sample(index), pid) for index, pid in self.switches)
        if not self.has_activation_history:
            activations = ()
        return Timeline(watched, samples, activations, switches, self.has_activation_history)


def run_of(count: int, **kwargs) -> list[Reading]:
    """The same reading `count` times."""
    return [reading(**kwargs)] * count


@dataclass
class ScriptedProbe:
    """Replays a script to a real Witness: one reading per read, activations fired and switches
    declared during the read before the sample they belong to, then the last reading for ever."""

    script: Script
    declare: Callable[[int], None] | None = None
    reads: int = 0
    listening: bool = False
    on_activation: Callable[[AppSighting], None] | None = None
    fail_at_read: int | None = None
    fired: list[int] = field(default_factory=list)
    failed: threading.Event = field(default_factory=threading.Event)

    @property
    def exhausted(self) -> bool:
        """Whether every scripted reading was handed out."""
        return self.reads >= len(self.script.readings)

    def read(self) -> Reading:
        """The next scripted reading."""
        if self.fail_at_read is not None and self.reads == self.fail_at_read:
            self.failed.set()
            raise OSError("the accessibility server did not answer")

        self._fire_what_comes_before(self.reads + 1)
        index = min(self.reads, len(self.script.readings) - 1)
        self.reads += 1
        return self.script.readings[index]

    def listen_for_activations(self, on_activation: Callable[[AppSighting], None]) -> bool:
        """Listen when the script offers an activation history."""
        if not self.script.has_activation_history:
            return False
        self.on_activation, self.listening = on_activation, True
        return True

    def stop_listening(self) -> None:
        """Stop listening."""
        self.listening = False

    def _fire_what_comes_before(self, next_index: int) -> None:
        for index, app in self.script.activations:
            if self.on_activation is not None and self.reads < index <= next_index and index not in self.fired:
                self.fired.append(index)
                self.on_activation(app)
        for index, pid in self.script.switches:
            if self.declare is not None and self.reads < index <= next_index:
                self.declare(pid)


# --- the scripted disturbances, shared by the judge's tests and the thread's ---------------------


JUMP = (900.0, 120.0)


def quiet() -> Script:
    return Script(tuple(run_of(50)))


def steal_of_one_sample() -> Script:
    return Script(tuple(run_of(20) + run_of(1, front=TARGET) + run_of(19)))


def steal_between_samples(has_activation_history: bool = True) -> Script:
    return Script(tuple(run_of(40)), activations=((20.3, TARGET), (20.6, USER)),
                  has_activation_history=has_activation_history)


def pointer_jitter() -> Script:
    wobble = [(REST[0] + (1.0 if index % 2 else -1.0), REST[1] + (1.0 if index % 3 else -1.0)) for index in range(40)]
    return Script(tuple(reading(pointer=point) for point in wobble))


def pointer_jump() -> Script:
    return Script(tuple(run_of(25) + run_of(15, pointer=JUMP)))


def pointer_drift() -> Script:
    return Script(tuple(reading(pointer=(REST[0] + index, REST[1])) for index in range(10)))


def declared_switch() -> Script:
    return Script(tuple(run_of(20) + run_of(20, front=OTHER)), activations=((19.8, OTHER),),
                  switches=((19.5, OTHER.pid),))


def undeclared_switch() -> Script:
    return Script(tuple(run_of(20) + run_of(20, front=OTHER)))


def steal_after_a_declared_switch() -> Script:
    readings = run_of(10) + run_of(10, front=OTHER) + run_of(2, front=TARGET) + run_of(10, front=OTHER)
    return Script(tuple(readings), switches=((9.5, OTHER.pid),))


def bring_forward(returns: bool = True, pointer_back: bool = True) -> Script:
    after = REST if pointer_back else JUMP
    readings = run_of(20) + run_of(10, front=TARGET, pointer=JUMP)
    if returns:
        readings += run_of(20, pointer=after)
    return Script(tuple(readings))


def two_bring_forwards() -> Script:
    return Script(tuple(run_of(10) + run_of(5, front=TARGET) + run_of(10) + run_of(5, front=TARGET) + run_of(10)))


def raised_without_activation() -> Script:
    return Script(tuple(run_of(20) + run_of(5, key=WINDOWS[TARGET.pid]) + run_of(15)))


def new_focused_window_in_the_users_app() -> Script:
    return Script(tuple(run_of(20) + run_of(20, focused=SECOND_USER_WINDOW)))


def unreadable_moments() -> Script:
    return Script(tuple(run_of(10) + run_of(3, front=None) + run_of(27)))


def blind() -> Script:
    return Script(tuple(run_of(30, front=None)))


def steal_seen_by_both() -> Script:
    return Script(tuple(run_of(20) + run_of(5, front=TARGET) + run_of(15)), activations=((19.9, TARGET), (24.9, USER)))
