from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from runtime.realtime.enums import EventKind
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene

TOOL_FIRST = "tool-then-stop"
STOP_FIRST = "stop-then-tool"
STOP_SAMPLE_COUNT = 40


@dataclass(frozen=True)
class StopObservation:
    order: str
    dispatch_counts: tuple[int, ...]
    stop_latencies_ms: tuple[float, ...]

    @property
    def p50_ms(self) -> float:
        """Median local latency from the start of step until the stop flag is set."""
        return _percentile(self.stop_latencies_ms, 0.50)

    @property
    def p95_ms(self) -> float:
        """95th percentile local latency from the start of step until the stop flag is set."""
        return _percentile(self.stop_latencies_ms, 0.95)


class TimedStopFlag(StopFlag):
    def __init__(self) -> None:
        super().__init__()
        self.set_at_seconds: float | None = None

    def set_if_current(self, revision: int | None) -> bool:
        """Record the first moment the stop flag is set and apply the base behavior."""
        applied = super().set_if_current(revision)
        if applied and self.set_at_seconds is None:
            self.set_at_seconds = time.perf_counter()
        return applied


def measure_stop_preemption(order: str = TOOL_FIRST, runs: int = STOP_SAMPLE_COUNT) -> StopObservation:
    """Run real LiveAgent.step with a tool call and a heard stop in the same poll.

    Args:
        order: Which event comes first in the poll batch, tool-then-stop or stop-then-tool.
        runs: How many independent runs to time.

    Returns:
        The per-run action dispatch counts and local latencies through the stop flag.
    """
    dispatch_counts: list[int] = []
    latencies: list[float] = []
    for _ in range(runs):
        scene = Scene(_stop_batch(order))
        stop = TimedStopFlag()
        scene.stop = stop
        agent = scene.agent()
        started_at = time.perf_counter()
        agent.step(0.0)
        if not stop.is_set() or stop.set_at_seconds is None:
            raise AssertionError("the stop flag was not set")
        dispatch_counts.append(len(scene.executor.actions))
        latencies.append((stop.set_at_seconds - started_at) * 1000.0)
    return StopObservation(order, tuple(dispatch_counts), tuple(latencies))


def measure_control_dispatch(runs: int = STOP_SAMPLE_COUNT) -> tuple[int, ...]:
    """Run the same tool call with no stop event and record its action dispatch count."""
    counts: list[int] = []
    for _ in range(runs):
        scene = Scene(_tool_batch())
        scene.agent().step(0.0)
        counts.append(len(scene.executor.actions))
    return tuple(counts)


def test_stop_observation_p50_averages_the_two_middle_samples() -> None:
    observation = StopObservation(TOOL_FIRST, (0,), (1.0, 2.0, 10.0, 100.0))

    assert observation.p50_ms == 6.0


def test_stop_preemption_reports_dispatch_counts_and_local_p95_latency() -> None:
    observations = [measure_stop_preemption(order) for order in (TOOL_FIRST, STOP_FIRST)]
    control_counts = measure_control_dispatch()
    control_distribution = dict(sorted(Counter(control_counts).items()))
    print(f"\nstop preemption control tool-only: runs={len(control_counts)} "
          f"dispatches={control_distribution}")
    for observation in observations:
        distribution = dict(sorted(Counter(observation.dispatch_counts).items()))
        print(f"\nstop preemption {observation.order}: runs={len(observation.dispatch_counts)} "
              f"dispatches={distribution} p50_ms={observation.p50_ms:.3f} p95_ms={observation.p95_ms:.3f}")
        assert len(observation.dispatch_counts) == STOP_SAMPLE_COUNT
        assert all(count == 0 for count in observation.dispatch_counts)
        assert all(latency >= 0.0 for latency in observation.stop_latencies_ms)
        assert 0.0 <= observation.p50_ms <= observation.p95_ms
    assert len(control_counts) == STOP_SAMPLE_COUNT
    assert all(count == 1 for count in control_counts)


def _tool_batch() -> list[RealtimeEvent]:
    return [RealtimeEvent(kind=EventKind.TOOL_CALL, call_id="call-1", tool="act",
                          arguments={"lines": ["press #1"]})]


def _stop_batch(order: str) -> list[RealtimeEvent]:
    tool = _tool_batch()
    stop = [RealtimeEvent(kind=EventKind.HEARD, text="stop")]
    if order == TOOL_FIRST:
        return [*tool, *stop]
    if order == STOP_FIRST:
        return [*stop, *tool]
    raise ValueError(f"unknown stop batch order: {order!r}")


def _percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 3)
    weight = position - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * weight, 3)
