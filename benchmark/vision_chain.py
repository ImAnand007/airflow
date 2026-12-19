from __future__ import annotations

import argparse
import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace

from benchmark import paired
from benchmark.tally import tally_scene
from benchmark.vision_chain_scale import (Allowed, GrabFactory, Reader, ReaderObservation, Scaler, TextGraphics,
                                          allow_looking, count_readings, deny_looking, memory_grab_for,
                                          observing_reader, scale_grab_factory, scaler_for)
from benchmark.vision_scene import SCALES, Scene, build_scene, snapshot_for
from runtime import vision
from runtime.snapshot import Element, Snapshot
from runtime.host.recognition import UI_LEVEL, read_text

LANGUAGES = ("es-ES", "en-US")
MODES = ("accurate", "fast", "default")
FORCED_MODES = ("accurate", "fast")
MODE_LEVELS = {"accurate": "accurate", "fast": "fast", "default": UI_LEVEL}
MEASURED_RUNS = 20
WARM_UP_RUNS = 1
P50_PERCENT = 50.0
P95_PERCENT = 95.0
PRIVATE_BUNDLE_ID = "com.apple.mail"
PRIVATE_APP_NAME = "Mail"
SENSITIVE_WINDOW = "Password settings"
SENSITIVE_LABEL = "Password"
SENSITIVE_BOX = [0.05, 0.05, 0.2, 0.05]
PRIVACY_CASES = ("permission_denied", "private_app", "sensitive_snapshot", "sensitive_reading")


@dataclass(frozen=True)
class BenchmarkSetup:
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    scenes: tuple[Scene, ...] | None = None
    read: Reader = read_text
    allowed: Allowed = allow_looking
    grab_factory: GrabFactory = memory_grab_for
    scale_1x: bool = False
    scaler: Scaler | None = None
    graphics: TextGraphics | None = None


@dataclass(frozen=True)
class SceneSummary:
    scale: int
    image_width: int
    image_height: int
    frame: tuple[float, float, float, float]
    expected: int
    known_in_ax: int
    matched: int
    missing: int
    unmatched: int
    wrong_position: int
    readings_without_labels: int
    readings_with_labels_without_added_elements: int
    readings_with_added_elements: int
    p50_ms: float
    p95_ms: float


@dataclass(frozen=True)
class ModeSummary:
    level: str
    expected: int
    matched: int
    missing: int
    unmatched: int
    wrong_position: int
    privacy_checked: int
    privacy_suppressed: int
    p50_ms: float
    p95_ms: float
    scenes: dict[str, SceneSummary]


@dataclass(frozen=True)
class BenchmarkSummary:
    measured_runs: int
    warm_up_runs: int
    languages: tuple[str, ...]
    scale_1x: bool
    modes: dict[str, ModeSummary]


@dataclass(frozen=True)
class _Measurement:
    scene: Scene
    grab_factory: GrabFactory
    reader: Reader
    allowed: Allowed


def reader_for_mode(mode: str, read: Reader) -> Reader:
    """Return a reader that forces the mode's level, or the shipped reader for the default mode."""
    if mode == "default":
        return read

    if mode not in FORCED_MODES:
        raise ValueError(f"mode must be one of {MODES}")

    def forced(image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
               max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        return read(image, languages, min_confidence, max_words_per_line, level=mode)

    return forced


def run_benchmark(setup: BenchmarkSetup = BenchmarkSetup()) -> BenchmarkSummary:
    """Run production vision augment on in-memory scenes for every mode and privacy case."""
    scenes = _validate_setup(setup)
    if setup.scale_1x:
        grab_factory = scale_grab_factory(setup.grab_factory, scaler_for(setup.scaler, setup.graphics))
        setup = replace(setup, grab_factory=grab_factory)

    modes = {mode: _measure_mode(scenes, setup, mode) for mode in MODES}

    return BenchmarkSummary(measured_runs=setup.runs, warm_up_runs=setup.warm_up_runs,
                            languages=LANGUAGES, scale_1x=setup.scale_1x, modes=modes)


def main(argv: Sequence[str] | None = None, *, setup: BenchmarkSetup | None = None) -> int:
    """Print the vision chain benchmark summary as JSON."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.vision_chain",
        description="Measure production vision augment on in-memory synthetic windows with local OCR.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS, help="measured runs per mode per scene")
    parser.add_argument("--scale-1x", action="store_true",
                        help="scale 1x synthetic grabs with production scale_for_text")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON (the default)")
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")

    base = setup if setup is not None else BenchmarkSetup()
    selected = replace(base, runs=options.runs, scale_1x=options.scale_1x or base.scale_1x)
    print(json.dumps(asdict(run_benchmark(selected)), ensure_ascii=False, indent=2))

    return 0


def _validate_setup(setup: BenchmarkSetup) -> tuple[Scene, ...]:
    if setup.runs < 1:
        raise ValueError("runs must be at least one")

    if setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")

    scenes = setup.scenes if setup.scenes is not None else tuple(build_scene(scale) for scale in SCALES)
    if not scenes or len({scene.name for scene in scenes}) != len(scenes):
        raise ValueError("scenes must be non-empty with unique names")

    for scene in scenes:
        if not any(not label.is_known_in_ax for label in scene.labels):
            raise ValueError("a scene needs a visible label that is not already in AX")
        left, top, width, height = scene.frame
        if not all(math.isfinite(value) for value in (left, top, width, height)) or width <= 0 or height <= 0:
            raise ValueError("a scene frame needs four finite numbers with positive width and height")

    return scenes


def _measure_mode(scenes: Sequence[Scene], setup: BenchmarkSetup, mode: str) -> ModeSummary:
    reader = reader_for_mode(mode, setup.read)
    results: dict[str, SceneSummary] = {}
    timings: list[float] = []
    for scene in scenes:
        summary, scene_timings = _measure_scene(scene, setup, reader)
        results[scene.name] = summary
        timings.extend(scene_timings)

    probe = _Measurement(scenes[0], setup.grab_factory, reader, setup.allowed)
    suppressed = sum(1 for case in PRIVACY_CASES if _probe_privacy(probe, case))

    return ModeSummary(
        level=MODE_LEVELS[mode],
        expected=sum(item.expected for item in results.values()),
        matched=sum(item.matched for item in results.values()),
        missing=sum(item.missing for item in results.values()),
        unmatched=sum(item.unmatched for item in results.values()),
        wrong_position=sum(item.wrong_position for item in results.values()),
        privacy_checked=len(PRIVACY_CASES),
        privacy_suppressed=suppressed,
        p50_ms=_percentile(timings, P50_PERCENT),
        p95_ms=_percentile(timings, P95_PERCENT),
        scenes=results,
    )


def _measure_scene(scene: Scene, setup: BenchmarkSetup, reader: Reader) -> tuple[SceneSummary, list[float]]:
    observation = ReaderObservation()
    measurement = _Measurement(scene, setup.grab_factory, observing_reader(reader, observation), setup.allowed)
    for _ in range(setup.warm_up_runs):
        _run_augment(snapshot_for(scene), measurement)

    runs = []
    label_counts: list[int | None] = []
    for _ in range(setup.runs):
        observation.returned_label_count = None
        runs.append(_run_augment(snapshot_for(scene), measurement))
        label_counts.append(observation.returned_label_count)

    timings = [elapsed_ms for _, elapsed_ms in runs]
    frames = [added for added, _ in runs]
    readings = count_readings(label_counts, [len(added) for added in frames])

    counts = tally_scene(scene.labels, frames)
    summary = SceneSummary(
        scale=scene.scale, image_width=scene.image_width, image_height=scene.image_height, frame=scene.frame,
        expected=counts.expected, known_in_ax=counts.known_in_ax,
        matched=counts.matched, missing=counts.missing, unmatched=counts.unmatched,
        wrong_position=counts.wrong_position,
        readings_without_labels=readings.readings_without_labels,
        readings_with_labels_without_added_elements=readings.readings_with_labels_without_added_elements,
        readings_with_added_elements=readings.readings_with_added_elements,
        p50_ms=_percentile(timings, P50_PERCENT), p95_ms=_percentile(timings, P95_PERCENT),
    )

    return summary, timings


def _run_augment(snapshot: Snapshot, measurement: _Measurement) -> tuple[tuple[Element, ...], float]:
    baseline = len(snapshot.elements)
    grab = measurement.grab_factory(measurement.scene)
    started = time.perf_counter()
    vision.augment(snapshot, grab=grab, read=measurement.reader, allowed=measurement.allowed)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return tuple(snapshot.elements[baseline:]), elapsed_ms


def _privacy_snapshot(scene: Scene, case: str) -> Snapshot:
    snapshot = snapshot_for(scene)
    if case == "private_app":
        snapshot.app = {**snapshot.app, "name": PRIVATE_APP_NAME, "bundle_id": PRIVATE_BUNDLE_ID}
    elif case == "sensitive_snapshot":
        snapshot.window = SENSITIVE_WINDOW

    return snapshot


def _probe_privacy(measurement: _Measurement, case: str) -> bool:
    snapshot = _privacy_snapshot(measurement.scene, case)
    baseline = len(snapshot.elements)
    counts = [0, 0]
    base_grab = measurement.grab_factory(measurement.scene)

    def grab(pid: int) -> tuple[object, list[float]]:
        counts[0] += 1
        return base_grab(pid)

    base_read = _sensitive_reader(measurement.reader) if case == "sensitive_reading" else measurement.reader

    def read(image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
             max_words_per_line: int = 8,
             level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        counts[1] += 1
        return base_read(image, languages, min_confidence, max_words_per_line, level=level)

    allowed = deny_looking if case == "permission_denied" else allow_looking
    vision.augment(snapshot, grab=grab, read=read, allowed=allowed)
    expected = (1, 1) if case == "sensitive_reading" else (0, 0)

    return len(snapshot.elements) == baseline and tuple(counts) == expected


def _sensitive_reader(reader: Reader) -> Reader:
    def read(image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
             max_words_per_line: int = 8,
             level: str = UI_LEVEL) -> list[tuple[str, list[float]]]:
        found = reader(image, languages, min_confidence, max_words_per_line, level=level)

        return [*found, (SENSITIVE_LABEL, list(SENSITIVE_BOX))]

    return read


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


if __name__ == "__main__":
    raise SystemExit(main())
