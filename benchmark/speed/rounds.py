from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from benchmark.isolation import environment
from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedBrain, SimulatedExecutor, SimulatedUsage
from benchmark.speed.restless import PricedReader
from benchmark.speed.run import SpeedSession
from benchmark.speed.schema import AppBehavior
from runtime.actions import Action
from runtime.longtask import AutomaticTurns
from runtime.planner import Call

ROUND_LIMIT = 16
FIRST_LINE_MS = 1000.0
LINE_GAP_MS = 10.0
APP_DELAY_MS = 250.0
REPLY_TAIL_MS = 250.0
PRESSES = (("press #2",), ("press #3",), ("press #4",), ("done",))
FORM = AppBehavior(name="Safari", bundle_id="com.apple.Safari", labels=("Name", "Country", "Region", "Send"))
KEYPAD = AppBehavior(name="Safari", bundle_id="com.apple.Safari", labels=("A", "E", "O", "T"), disables_pressed=True)


@dataclass(frozen=True)
class RoundScenario:
    name: str
    request: str
    replies: tuple[tuple[str, ...], ...]
    app: AppBehavior
    tail_ms: float = 0.0            # how long the reply goes on after its last line
    is_restless: bool = False       # whether the page says that something changed while it is read


@dataclass(frozen=True)
class RoundObservation:
    scenario: str
    planner_calls: int
    window_tree_reads: int
    own_milliseconds: float
    finished: bool


class PageBrain(SimulatedBrain):
    cloud = True

    def __init__(self, scenario: RoundScenario, clock: SimulatedClock, usage: SimulatedUsage) -> None:
        super().__init__(scenario.replies, clock, usage, FIRST_LINE_MS, LINE_GAP_MS)
        self.last = Call()
        self.tail_ms = scenario.tail_ms

    def plan(self, lang: str, transcript: str, snap: object, history: list[str]) -> Iterator[Action]:
        """Yield the next scripted reply; it takes no picture, so nothing asks for the screen."""
        yield from super().plan(lang, transcript, snap, history)
        self.clock.sleep(self.tail_ms / 1000.0)
        self.usage.model_ms += self.tail_ms


def round_scenarios() -> tuple[RoundScenario, ...]:
    """The shapes of a round on a page that the live logs show most."""
    return (
        RoundScenario("press-then-wait", "order the book",
                      (("press #2", "wait"), ("press #3", "wait"), ("press #4", "wait"), ("done",)), FORM),
        RoundScenario("keys-that-stay-used", "guess the word",
                      (("press #2", "press #3", "press #4"), ("press #5",), ("done",)), KEYPAD),
        RoundScenario("press-while-the-reply-goes-on", "order the book", PRESSES, FORM, tail_ms=REPLY_TAIL_MS),
        RoundScenario("press-on-a-page-that-never-rests", "order the book", PRESSES, FORM, is_restless=True),
    )


def measure_rounds(scenario: RoundScenario) -> RoundObservation:
    """Run one scenario over the real Session and return what the loop spent outside the model and the app."""
    clock, usage = SimulatedClock(), SimulatedUsage()
    app = SimulatedApp(scenario.app, clock=clock)
    reader = PricedReader(app, clock)
    executor = SimulatedExecutor(app, clock, usage, APP_DELAY_MS)
    brain = PageBrain(scenario, clock, usage)
    session = SpeedSession(brain, executor, reader, log=lambda *_: None,
                           watch_factory=reader.listens if scenario.is_restless else lambda: None)
    session.monotonic = clock.now

    started_at = executor.started_at = clock.now()
    with environment({"AIRFLOW_WORLD": "0"}):       # made-up tasks teach nothing to this Mac
        report = session.handle(scenario.request, "en", max_rounds=AutomaticTurns(ROUND_LIMIT))
    own = (clock.now() - started_at) * 1000.0 - usage.model_ms - usage.app_ms

    return RoundObservation(scenario.name, brain.calls, reader.window_reads, round(own, 1),
                            bool(report.finished and not report.error))
