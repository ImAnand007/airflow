from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypedDict

from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedBrain, SimulatedExecutor, SimulatedReader, SimulatedUsage
from benchmark.speed.run import SpeedSession
from benchmark.speed.scenarios import NOTES
from runtime.actions import Action
from runtime.binding import Node
from runtime.result import DONE, Result
from vendor.opendive.mac.walk import Limits

FOUR_ACTION_COUNT = 4
FIRST_LINE_MS = 5.0
LINE_GAP_MS = 1.0
APP_DELAY_MS = 1.0
VERIFIED_DETAIL = "the effect was read back"
UNVERIFIED_DETAIL = "accepted by the app; no change was read back"


@dataclass(frozen=True)
class SequenceScenario:
    name: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class SequenceTimings:
    first_line_ms: float = FIRST_LINE_MS
    line_gap_ms: float = LINE_GAP_MS
    app_delay_ms: float = APP_DELAY_MS


class WindowInfo(TypedDict):
    title: str
    tree: Node | None
    focused: Node | None


class WindowLimits(TypedDict):
    max_nodes: int
    budget_s: float
    max_depth: int
    max_children: int


class WindowStats(TypedDict, total=False):
    nodes: int
    unread: int
    truncated: str | None
    deepest: int
    failed: int
    depth_capped: int
    children_dropped: int
    ms: float
    limits: WindowLimits
    error: str
    scope: str


@dataclass(frozen=True)
class SequenceObservation:
    scenario: str
    verified: bool
    ax_tree_reads: int
    successful_actions: int
    local_wait_ms: float
    finished: bool


@dataclass
class EvidenceResult(Result):
    verified: bool = False


class CountingReader(SimulatedReader):
    def __init__(self, app: SimulatedApp, clock: SimulatedClock) -> None:
        super().__init__(app, clock)
        self.window_reads = 0
        self.pumped_seconds = 0.0

    def window(self, pid: int, limits: Limits | None = None) -> tuple[WindowInfo, WindowStats]:
        """Count one window tree read and return the simulated tree."""
        self.window_reads += 1
        return super().window(pid, limits)

    def pump(self, seconds: float = 0.05) -> None:
        """Record the simulated local wait and advance the simulated clock."""
        if seconds > 0:
            self.pumped_seconds += seconds
        super().pump(seconds)


class EvidenceExecutor(SimulatedExecutor):
    def __init__(self, app: SimulatedApp, clock: SimulatedClock, usage: SimulatedUsage,
                 app_delay_ms: float, verified: bool) -> None:
        super().__init__(app, clock, usage, app_delay_ms)
        self.verified = verified
        self.results: list[Result] = []

    def run(self, action: Action, snap: object, lang: str, wait: bool = True) -> Result:
        """Run the simulated action and return evidence with verified and detail set."""
        base = super().run(action, snap, lang, wait)
        result = EvidenceResult(
            base.status,
            base.action,
            VERIFIED_DETAIL if self.verified else UNVERIFIED_DETAIL,
            fallback=base.fallback,
            risk=base.risk,
            ms=base.ms,
            label=base.label,
            app=base.app,
            target_app=base.target_app,
            new_tab=base.new_tab,
            verified=self.verified,
        )
        self.results.append(result)
        return result


def sequence_scenarios() -> tuple[SequenceScenario, ...]:
    """Return the four-action same-window sequences measured verified and unverified."""
    return (
        SequenceScenario("targetless-four-actions",
                         ("key cmd+s", "key cmd+c", "key cmd+v", "key cmd+z")),
        SequenceScenario("targeted-next-action",
                         ("key cmd+s", "press #2", "key cmd+c", "press #4")),
    )


def measure_sequence(scenario: SequenceScenario, verified: bool,
                     timings: SequenceTimings = SequenceTimings()) -> SequenceObservation:
    """Run one four-action sequence once over the real Session with speed fakes.

    Args:
        scenario: The action lines to stream in one reply.
        verified: Whether every result carries verified evidence.
        timings: Simulated planner and app timings for the run.

    Returns:
        The measured AX tree reads, successful actions and simulated local wait.
    """
    clock, usage = SimulatedClock(), SimulatedUsage()
    app = SimulatedApp(NOTES, clock=clock)
    reader = CountingReader(app, clock)
    executor = EvidenceExecutor(app, clock, usage, timings.app_delay_ms, verified)
    brain = SimulatedBrain(((*scenario.actions, "done"),), clock, usage,
                           timings.first_line_ms, timings.line_gap_ms)
    session = SpeedSession(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
    session.monotonic = clock.now
    executor.started_at = clock.now()

    report = session.handle(scenario.name, "en")
    successful = sum(1 for result in executor.results if result.ok and result.status == DONE)
    return SequenceObservation(
        scenario=scenario.name,
        verified=verified,
        ax_tree_reads=reader.window_reads,
        successful_actions=successful,
        local_wait_ms=round(reader.pumped_seconds * 1000.0, 1),
        finished=bool(report.finished and not report.error and not report.stopped),
    )


def measure_sequences(timings: SequenceTimings = SequenceTimings()) -> tuple[SequenceObservation, ...]:
    """Measure every sequence once verified and once unverified."""
    return tuple(
        measure_sequence(scenario, verified, timings)
        for scenario in sequence_scenarios()
        for verified in (True, False)
    )


def format_sequence_report(observations: Sequence[SequenceObservation]) -> str:
    """Format sequence observations as a plain text table for pytest output."""
    header = (f"{'scenario':<26}{'verified':>10}{'ax_reads':>10}"
              f"{'actions':>9}{'wait_ms':>10}{'finished':>10}")
    rows = [
        f"{observation.scenario:<26}{str(observation.verified):>10}"
        f"{observation.ax_tree_reads:>10}{observation.successful_actions:>9}"
        f"{observation.local_wait_ms:>10.1f}{str(observation.finished):>10}"
        for observation in observations
    ]
    return "\n".join((header, *rows))
