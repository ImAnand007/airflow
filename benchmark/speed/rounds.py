from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from benchmark.isolation import environment
from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedBrain, SimulatedExecutor, SimulatedUsage
from benchmark.speed.run import SpeedSession
from benchmark.speed.schema import AppBehavior
from benchmark.speed.sequence import CountingReader, WindowInfo, WindowStats
from runtime.actions import Action
from runtime.longtask import AutomaticTurns
from runtime.planner import Call
from vendor.opendive.mac.walk import Limits

ROUND_LIMIT = 16
FIRST_LINE_MS = 1000.0
LINE_GAP_MS = 10.0
APP_DELAY_MS = 250.0
TREE_READ_MS = 100.0
FORM = AppBehavior(name="Safari", bundle_id="com.apple.Safari", labels=("Name", "Country", "Region", "Send"))
KEYPAD = AppBehavior(name="Safari", bundle_id="com.apple.Safari", labels=("A", "E", "O", "T"), disables_pressed=True)


@dataclass(frozen=True)
class RoundScenario:
    name: str
    request: str
    replies: tuple[tuple[str, ...], ...]
    app: AppBehavior


@dataclass(frozen=True)
class RoundObservation:
    scenario: str
    planner_calls: int
    window_tree_reads: int
    own_milliseconds: float
    finished: bool


class PageBrain(SimulatedBrain):
    cloud = True

    def __init__(self, replies: Sequence[Sequence[str]], clock: SimulatedClock, usage: SimulatedUsage) -> None:
        super().__init__(replies, clock, usage, FIRST_LINE_MS, LINE_GAP_MS)
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: object, history: list[str]) -> Iterator[Action]:
        """Yield the next scripted reply; it takes no picture, so nothing asks for the screen."""
        yield from super().plan(lang, transcript, snap, history)


class PricedReader(CountingReader):
    def window(self, pid: int, limits: Limits | None = None) -> tuple[WindowInfo, WindowStats]:
        """Read the simulated tree and spend what a walk of a page costs."""
        read = super().window(pid, limits)
        self.clock.sleep(TREE_READ_MS / 1000.0)

        return read


def round_scenarios() -> tuple[RoundScenario, ...]:
    """The shapes of a round on a page that the live logs show most."""
    return (
        RoundScenario("press-then-wait", "order the book",
                      (("press #2", "wait"), ("press #3", "wait"), ("press #4", "wait"), ("done",)), FORM),
        RoundScenario("keys-that-stay-used", "guess the word",
                      (("press #2", "press #3", "press #4"), ("press #5",), ("done",)), KEYPAD),
    )


def measure_rounds(scenario: RoundScenario) -> RoundObservation:
    """Run one scenario over the real Session and return what the loop spent outside the model and the app."""
    clock, usage = SimulatedClock(), SimulatedUsage()
    app = SimulatedApp(scenario.app, clock=clock)
    reader = PricedReader(app, clock)
    executor = SimulatedExecutor(app, clock, usage, APP_DELAY_MS)
    brain = PageBrain(scenario.replies, clock, usage)
    session = SpeedSession(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
    session.monotonic = clock.now

    started_at = executor.started_at = clock.now()
    with environment({"AIRFLOW_WORLD": "0"}):       # made-up tasks teach nothing to this Mac
        report = session.handle(scenario.request, "en", max_rounds=AutomaticTurns(ROUND_LIMIT))
    own = (clock.now() - started_at) * 1000.0 - usage.model_ms - usage.app_ms

    return RoundObservation(scenario.name, brain.calls, reader.window_reads, round(own, 1),
                            bool(report.finished and not report.error))
