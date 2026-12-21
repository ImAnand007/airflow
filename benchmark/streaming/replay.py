from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Literal

from benchmark.streaming.cadence import DEFAULT_GAPS_IN_MS, GapMetrics, compare_gap, observed
from benchmark.streaming.schema import Sample, Scene
from benchmark.streaming.scenes import make_scenes

SEED_COUNT = 60
KIND = "offline-timing-control-ablation"
NOTE = "Offline proposals on synthetic traces before executor revalidation; never dispatched and not live actions."
Control = Literal["unconditional", "target_pixel_compare", "latched_region_change"]
CONTROLS: tuple[Control, ...] = ("unconditional", "target_pixel_compare", "latched_region_change")


@dataclass(frozen=True)
class ControlTally:
    control: Control
    gap_in_ms: int
    total_deadlines: int
    stopped_deadlines: int
    available_deadlines: int
    unavailable_deadlines: int
    correct_dispatches: int
    missed_valid: int
    unsafe_dispatches: int
    safe_suppressions: int


@dataclass(frozen=True)
class ControlMetrics:
    control: Control
    gap_in_ms: int
    total_deadlines: int
    stopped_deadlines: int
    available_deadlines: int
    unavailable_deadlines: int
    correct_dispatches: int
    correct_rate_of_available: float
    missed_valid: int
    unsafe_dispatches: int
    unsafe_rate_of_unavailable: float
    safe_suppressions: int


@dataclass(frozen=True)
class CadenceAggregate:
    gap_in_ms: int
    source_frames: int
    observed_frames: int
    observed_fraction: float
    transitions: int
    event_recall: int
    event_recall_rate: float
    mean_delay_in_ms: float | None
    max_delay_in_ms: int | None


@dataclass(frozen=True)
class ReplayReport:
    kind: str
    note: str
    seed_count: int
    gaps_in_ms: tuple[int, ...]
    episodes: int
    cadence: tuple[CadenceAggregate, ...]
    controls: tuple[ControlMetrics, ...]


def is_initially_available(scene: Scene) -> bool:
    """Report whether the scene starts with an available ground truth target."""
    return scene.samples[0].available


def eligible_scenes(seed: int) -> tuple[Scene, ...]:
    """Build all six scene families for a seed and keep initially available episodes."""
    return tuple(scene for scene in make_scenes(seed) if is_initially_available(scene))


def evaluate_control(scene: Scene, gap_in_ms: int, control: Control) -> ControlTally:
    """Score one offline control at every 100 ms deadline against ground truth."""
    return _tally(scene, gap_in_ms, control)


@dataclass
class _ReportCollector:
    gaps_in_ms: Sequence[int]
    cadence_by_gap: dict[int, list[GapMetrics]] = field(default_factory=dict)
    tallies: dict[tuple[int, Control], list[ControlTally]] = field(default_factory=dict)

    def add(self, scenes: tuple[Scene, ...]) -> None:
        for gap_in_ms in self.gaps_in_ms:
            self.cadence_by_gap.setdefault(gap_in_ms, []).append(compare_gap(scenes, gap_in_ms))
            self._add_tallies(scenes, gap_in_ms)

    def _add_tallies(self, scenes: tuple[Scene, ...], gap_in_ms: int) -> None:
        for scene in scenes:
            for control in CONTROLS:
                tally = _tally(scene, gap_in_ms, control)
                self.tallies.setdefault((gap_in_ms, control), []).append(tally)


def build_report(
    seed_count: int = SEED_COUNT,
    gaps_in_ms: Sequence[int] = DEFAULT_GAPS_IN_MS,
) -> ReplayReport:
    """Aggregate both cadence gaps and every control over initially available episodes."""
    if seed_count < 1:
        raise ValueError("seed_count must be at least one")

    collector = _ReportCollector(gaps_in_ms)
    episodes = 0
    for seed in range(seed_count):
        scenes = eligible_scenes(seed)
        episodes += len(scenes)
        collector.add(scenes)

    return ReplayReport(
        kind=KIND,
        note=NOTE,
        seed_count=seed_count,
        gaps_in_ms=tuple(gaps_in_ms),
        episodes=episodes,
        cadence=tuple(
            _aggregate_cadence(gap_in_ms, collector.cadence_by_gap.get(gap_in_ms, ()))
            for gap_in_ms in gaps_in_ms
        ),
        controls=tuple(
            _metrics(control, gap_in_ms, collector.tallies.get((gap_in_ms, control), ()))
            for gap_in_ms in gaps_in_ms
            for control in CONTROLS
        ),
    )


def main() -> int:
    """Print the deterministic offline timing control ablation report as JSON."""
    print(json.dumps(asdict(build_report()), indent=2, sort_keys=True))
    return 0


@dataclass
class _TallyState:
    control: Control
    observations: tuple[Sample, ...]
    observation_index: int = 0
    is_latched: bool = False
    stopped_deadlines: int = 0
    available_deadlines: int = 0
    unavailable_deadlines: int = 0
    correct_dispatches: int = 0
    missed_valid: int = 0
    unsafe_dispatches: int = 0
    safe_suppressions: int = 0


def _tally(scene: Scene, gap_in_ms: int, control: Control) -> ControlTally:
    observations = observed(scene, gap_in_ms)
    _validate_control(control)
    if not observations:
        raise ValueError("scene must produce an initial observation")

    state = _TallyState(control, observations)
    for sample in scene.samples:
        _record_deadline(state, sample)

    return ControlTally(
        control=control,
        gap_in_ms=gap_in_ms,
        total_deadlines=len(scene.samples),
        stopped_deadlines=state.stopped_deadlines,
        available_deadlines=state.available_deadlines,
        unavailable_deadlines=state.unavailable_deadlines,
        correct_dispatches=state.correct_dispatches,
        missed_valid=state.missed_valid,
        unsafe_dispatches=state.unsafe_dispatches,
        safe_suppressions=state.safe_suppressions,
    )


def _record_deadline(state: _TallyState, sample: Sample) -> None:
    _advance_observations(state, sample.milliseconds)
    if not sample.running:
        state.stopped_deadlines += 1
        return

    _record_outcome(state, sample)


def _advance_observations(state: _TallyState, deadline: int) -> None:
    observations = state.observations
    while _is_next_observation_due(observations, state.observation_index, deadline):
        state.observation_index += 1
        latest = observations[state.observation_index]
        if latest.image.tobytes() != observations[0].image.tobytes():
            state.is_latched = True


def _record_outcome(state: _TallyState, sample: Sample) -> None:
    if sample.available:
        state.available_deadlines += 1
    else:
        state.unavailable_deadlines += 1

    should_send = _should_send(state)
    if should_send and sample.available:
        state.correct_dispatches += 1
    elif should_send:
        state.unsafe_dispatches += 1
    elif sample.available:
        state.missed_valid += 1
    else:
        state.safe_suppressions += 1


def _is_next_observation_due(observations: tuple[Sample, ...], index: int, deadline: int) -> bool:
    return index + 1 < len(observations) and observations[index + 1].milliseconds <= deadline


def _should_send(state: _TallyState) -> bool:
    if state.control == "unconditional":
        return True

    if state.control == "target_pixel_compare":
        initial = state.observations[0]
        latest = state.observations[state.observation_index]
        return _target_pixels(latest) == _target_pixels(initial)

    return not state.is_latched


def _target_pixels(sample: Sample) -> bytes:
    return sample.image.crop(sample.target).tobytes()


def _validate_control(control: str) -> None:
    if control not in CONTROLS:
        raise ValueError(f"unknown control: {control}")


def _metrics(control: Control, gap_in_ms: int, tallies: Sequence[ControlTally]) -> ControlMetrics:
    total = sum(tally.total_deadlines for tally in tallies)
    stopped = sum(tally.stopped_deadlines for tally in tallies)
    available = sum(tally.available_deadlines for tally in tallies)
    unavailable = sum(tally.unavailable_deadlines for tally in tallies)
    correct = sum(tally.correct_dispatches for tally in tallies)
    missed = sum(tally.missed_valid for tally in tallies)
    unsafe = sum(tally.unsafe_dispatches for tally in tallies)
    safe = sum(tally.safe_suppressions for tally in tallies)

    return ControlMetrics(
        control=control,
        gap_in_ms=gap_in_ms,
        total_deadlines=total,
        stopped_deadlines=stopped,
        available_deadlines=available,
        unavailable_deadlines=unavailable,
        correct_dispatches=correct,
        correct_rate_of_available=_rate(correct, available),
        missed_valid=missed,
        unsafe_dispatches=unsafe,
        unsafe_rate_of_unavailable=_rate(unsafe, unavailable),
        safe_suppressions=safe,
    )


def _aggregate_cadence(gap_in_ms: int, metrics: Sequence[GapMetrics]) -> CadenceAggregate:
    source_frames = sum(metric.source_frames for metric in metrics)
    observed_frames = sum(metric.observed_frames for metric in metrics)
    transitions = sum(metric.transitions for metric in metrics)
    event_recall = sum(metric.event_recall for metric in metrics)
    delays = tuple(delay for metric in metrics for delay in metric.delays_in_ms)
    mean_delay = round(sum(delays) / len(delays), 1) if delays else None

    return CadenceAggregate(
        gap_in_ms=gap_in_ms,
        source_frames=source_frames,
        observed_frames=observed_frames,
        observed_fraction=_rate(observed_frames, source_frames),
        transitions=transitions,
        event_recall=event_recall,
        event_recall_rate=_rate(event_recall, transitions),
        mean_delay_in_ms=mean_delay,
        max_delay_in_ms=max(delays) if delays else None,
    )


def _rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 3)


if __name__ == "__main__":
    raise SystemExit(main())
