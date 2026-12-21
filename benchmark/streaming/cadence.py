from __future__ import annotations

import json
import statistics
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from benchmark.streaming.schema import (
    CadenceReport,
    GapMetrics,
    Sample,
    Scene,
    SceneMetrics,
)
from benchmark.streaming.scenes import IMAGE_WIDTH, SCENE_DURATION_IN_MS, make_scenes
from runtime.frames.encode import grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.schema import FramePolicy
from runtime.realtime.pacing import Pacing

DEFAULT_SEED = 0
DEFAULT_GAPS_IN_MS = (1000, 100)
KIND = "offline-simulated-cadence"
NOTE = "Offline simulated frames on an injected clock; delays measure frame cadence, not live latency."
CLOCK_TOLERANCE_IN_SECONDS = 1e-9
CHANGE_THRESHOLD = 2.0
JPEG_QUALITY = 70
HEARTBEAT_IN_SECONDS = SCENE_DURATION_IN_MS / 1000.0


@dataclass(frozen=True)
class _Transition:
    milliseconds: int
    available: bool


class _SimulatedClock:
    def __init__(self) -> None:
        self.now_in_seconds = 0.0

    def __call__(self) -> float:
        return self.now_in_seconds


def observed(scene: Scene, gap_in_ms: int) -> tuple[Sample, ...]:
    """Run one scene through the real change gate and pacing on an injected clock.

    Args:
        scene: Offline scene whose samples arrive in time order.
        gap_in_ms: Minimum interval between captured frames in milliseconds.

    Returns:
        The source samples that pass pacing and the change gate, in time order.
    """
    _validate_gap(gap_in_ms)
    clock = _SimulatedClock()
    # Pacing compares floats; the tolerance keeps exact 100 ms ticks from slipping below the gap.
    minimum_gap = gap_in_ms / 1000.0 - CLOCK_TOLERANCE_IN_SECONDS
    pacing = Pacing(max(0.0, minimum_gap), clock=clock)
    policy = FramePolicy(
        longest_edge_in_pixels=IMAGE_WIDTH,
        jpeg_quality=JPEG_QUALITY,
        change_threshold=CHANGE_THRESHOLD,
        heartbeat_in_seconds=HEARTBEAT_IN_SECONDS,
    )
    gate = ChangeGate(policy, clock=clock)
    selected: list[Sample] = []
    for sample in scene.samples:
        clock.now_in_seconds = sample.milliseconds / 1000.0
        if pacing.is_too_soon():
            continue
        pacing.note_capture()
        thumbnail = grayscale_thumbnail(sample.image, IMAGE_WIDTH, clock.now_in_seconds)
        if not gate.decide(thumbnail).should_keep:
            continue
        if not pacing.should_send(thumbnail.pixels):
            continue
        pacing.note_sent(thumbnail.pixels)
        selected.append(sample)

    return tuple(selected)


def compare_gap(scenes: Sequence[Scene], gap_in_ms: int) -> GapMetrics:
    """Summarize cadence, recall and delay for every scene at one gap."""
    _validate_gap(gap_in_ms)
    scene_metrics = tuple(_scene_metrics(scene, gap_in_ms) for scene in scenes)
    delays = tuple(delay for metrics in scene_metrics for delay in metrics.delays_in_ms)
    transitions = sum(metrics.transitions for metrics in scene_metrics)
    event_recall = sum(metrics.event_recall for metrics in scene_metrics)
    source_frames = sum(metrics.source_frames for metrics in scene_metrics)
    observed_frames = sum(metrics.observed_frames for metrics in scene_metrics)
    return GapMetrics(
        gap_in_ms=gap_in_ms,
        source_frames=source_frames,
        observed_frames=observed_frames,
        observed_fraction=_fraction(observed_frames, source_frames),
        transitions=transitions,
        event_recall=event_recall,
        event_recall_rate=_recall_rate(event_recall, transitions),
        delays_in_ms=delays,
        mean_delay_in_ms=_mean_delay(delays),
        max_delay_in_ms=max(delays) if delays else None,
        scenes=scene_metrics,
    )


def compare_gaps(
    scenes: Sequence[Scene],
    gaps_in_ms: Sequence[int] = DEFAULT_GAPS_IN_MS,
) -> tuple[GapMetrics, ...]:
    """Compare every named gap on the same scenes."""
    return tuple(compare_gap(scenes, gap_in_ms) for gap_in_ms in gaps_in_ms)


def build_report(
    seed: int = DEFAULT_SEED,
    gaps_in_ms: Sequence[int] = DEFAULT_GAPS_IN_MS,
) -> CadenceReport:
    """Run all named gaps for one seed and return the printable report model."""
    return CadenceReport(
        kind=KIND,
        note=NOTE,
        seed=seed,
        gaps=compare_gaps(make_scenes(seed), gaps_in_ms),
    )


def main() -> int:
    """Print the deterministic offline cadence report as JSON."""
    print(json.dumps(asdict(build_report()), indent=2, sort_keys=True))
    return 0


def _scene_metrics(scene: Scene, gap_in_ms: int) -> SceneMetrics:
    observations = observed(scene, gap_in_ms)
    transitions = _availability_transitions(scene.samples)
    delays: list[int] = []
    for index, transition in enumerate(transitions):
        next_transition_ms = transitions[index + 1].milliseconds if index + 1 < len(transitions) else None
        detected = _first_detected(observations, transition, next_transition_ms)
        if detected is not None:
            delays.append(detected.milliseconds - transition.milliseconds)
    return SceneMetrics(
        scene=scene.name,
        source_frames=len(scene.samples),
        observed_frames=len(observations),
        transitions=len(transitions),
        event_recall=len(delays),
        event_recall_rate=_recall_rate(len(delays), len(transitions)),
        delays_in_ms=tuple(delays),
        mean_delay_in_ms=_mean_delay(delays),
        max_delay_in_ms=max(delays) if delays else None,
    )


def _availability_transitions(samples: tuple[Sample, ...]) -> tuple[_Transition, ...]:
    transitions: list[_Transition] = []
    for previous, current in zip(samples, samples[1:]):
        if current.available != previous.available:
            transitions.append(_Transition(current.milliseconds, current.available))
    return tuple(transitions)


def _first_detected(
    observations: tuple[Sample, ...],
    transition: _Transition,
    next_transition_ms: int | None,
) -> Sample | None:
    previous: Sample | None = None
    for sample in observations:
        if sample.milliseconds < transition.milliseconds:
            previous = sample
            continue
        if next_transition_ms is not None and sample.milliseconds >= next_transition_ms:
            return None
        if _is_availability_change(previous, sample) and sample.available == transition.available:
            return sample
        return None
    return None


def _is_availability_change(previous: Sample | None, current: Sample) -> bool:
    return previous is None or previous.available != current.available


def _mean_delay(delays: Sequence[int]) -> float | None:
    if not delays:
        return None
    return round(statistics.fmean(delays), 1)


def _fraction(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 3)


def _recall_rate(detected: int, transitions: int) -> float | None:
    if transitions == 0:
        return None
    return round(detected / transitions, 3)


def _validate_gap(gap_in_ms: int) -> None:
    if gap_in_ms < 1:
        raise ValueError("gap_in_ms must be at least one")


if __name__ == "__main__":
    raise SystemExit(main())
