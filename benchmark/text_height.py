from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Protocol

from benchmark import label_matrix, paired
from benchmark.retina import SCALE, SyntheticWindow
from runtime.host.recognition import FAST_LEVEL

Label = tuple[str, list[float]]
LANGUAGES = label_matrix.LANGUAGES
MIN_CONFIDENCE = label_matrix.MIN_CONFIDENCE
MAX_WORDS_PER_LINE = label_matrix.MAX_WORDS_PER_LINE
MODES = label_matrix.MODES
MEASURED_RUNS = label_matrix.MEASURED_RUNS
WARM_UP_RUNS = label_matrix.WARM_UP_RUNS
P50_PERCENT = label_matrix.P50_PERCENT
P95_PERCENT = label_matrix.P95_PERCENT
MINIMUM_TEXT_HEIGHTS: tuple[float | None, ...] = (None, 0.03125, 0.016, 0.01, 0.005)


class _Point(Protocol):
    x: float
    y: float


class _Size(Protocol):
    width: float
    height: float


class _Rectangle(Protocol):
    origin: _Point
    size: _Size

    def boundingBox(self) -> _Rectangle: ...


class _TextCandidate(Protocol):
    def string(self) -> object: ...
    def confidence(self) -> float: ...
    def boundingBoxForRange_error_(self, text_range: tuple[int, int],
                                   error: object) -> tuple[_Rectangle, object] | _Rectangle | None: ...


class _Observation(Protocol):
    def topCandidates_(self, count: int) -> Sequence[_TextCandidate]: ...
    def boundingBox(self) -> _Rectangle: ...


class _VisionRequest(Protocol):
    def setRecognitionLevel_(self, level: object) -> None: ...
    def setUsesLanguageCorrection_(self, is_enabled: bool) -> None: ...
    def setRecognitionLanguages_(self, languages: list[str]) -> None: ...
    def setMinimumTextHeight_(self, height: float) -> None: ...
    def results(self) -> Sequence[_Observation] | None: ...


class _VisionSession(Protocol):
    request: _VisionRequest
    def perform(self, image: object) -> Sequence[_Observation] | None: ...


class _VisionFactory(Protocol):
    def __call__(self, settings: VisionSettings) -> _VisionSession: ...


@dataclass(frozen=True)
class VisionSettings:
    level: str
    languages: tuple[str, ...]
    minimum_text_height: float | None


@dataclass(frozen=True)
class HeightResult:
    minimum_text_height: float | None
    exact_recall: float
    folded_recall: float
    unexpected_tokens: int
    median_ms: float
    p95_ms: float


@dataclass(frozen=True)
class SweepSummary:
    measured_runs: int
    warm_up_runs: int
    label_count: int
    scale: int
    image_width: int
    image_height: int
    languages: tuple[str, ...]
    minimum_text_heights: tuple[float | None, ...]
    modes: dict[str, tuple[HeightResult, ...]]


class _HeightReader(Protocol):
    def __call__(self, image: object, settings: VisionSettings) -> list[Label]: ...


class _MacVisionSession:
    def __init__(self, settings: VisionSettings) -> None:
        import Vision
        self.request = Vision.VNRecognizeTextRequest.alloc().init()
        self.level = (Vision.VNRequestTextRecognitionLevelFast if settings.level == FAST_LEVEL
                      else Vision.VNRequestTextRecognitionLevelAccurate)
        self.settings = settings
        self.handler_class = Vision.VNImageRequestHandler

    def perform(self, image: object) -> Sequence[_Observation] | None:
        configure_request(self.request, self.settings, self.level)
        handler = self.handler_class.alloc().initWithCGImage_options_(image, {})
        ok, _ = handler.performRequests_error_([self.request], None)
        if not ok:
            return None

        return self.request.results()


def configure_request(request: _VisionRequest, settings: VisionSettings, level_constant: object) -> None:
    """Apply the fixed benchmark options and optional minimum text height to one request."""
    request.setRecognitionLevel_(level_constant)
    request.setUsesLanguageCorrection_(False)
    request.setRecognitionLanguages_(list(settings.languages))
    if settings.minimum_text_height is not None:
        request.setMinimumTextHeight_(float(settings.minimum_text_height))


def parse_observations(observations: Sequence[_Observation] | None,
                       minimum_confidence: float = MIN_CONFIDENCE,
                       max_words_per_line: int = MAX_WORDS_PER_LINE) -> list[Label]:
    """Convert Vision observations into text labels with top-left fraction boxes."""
    labels: list[Label] = []
    for observation in observations or ():
        candidates = observation.topCandidates_(1)
        if not candidates:
            continue
        best = candidates[0]
        text = str(best.string()).strip()
        if not text or float(best.confidence()) < minimum_confidence:
            continue
        labels.append((text, _fraction_box(observation.boundingBox())))
        labels.extend(_word_labels(best, text, max_words_per_line))

    return labels


def read_with_height(image: object, settings: VisionSettings,
                     make_session: _VisionFactory = _MacVisionSession) -> list[Label]:
    """Read text with this Mac's local Vision recognizer at one minimum text height."""
    session = make_session(settings)
    observations = session.perform(image)
    if observations is None:
        return []

    return parse_observations(observations)


@dataclass(frozen=True)
class SweepSetup:
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    window: SyntheticWindow | None = None
    read: _HeightReader = read_with_height


def run_sweep(setup: SweepSetup = SweepSetup()) -> SweepSummary:
    """Run the minimum text height sweep on the synthetic label matrix."""
    window = setup.window if setup.window is not None else label_matrix.build_matrix_window()

    return measure_sweep(window, setup)


def measure_sweep(window: SyntheticWindow, setup: SweepSetup = SweepSetup()) -> SweepSummary:
    """Measure every recognition mode and minimum text height on one matrix window."""
    _validate_setup(window, setup)
    modes = {level: _measure_mode(window, setup, level) for level in MODES}

    return SweepSummary(
        measured_runs=setup.runs,
        warm_up_runs=setup.warm_up_runs,
        label_count=len(window.expected_labels),
        scale=SCALE,
        image_width=label_matrix.WINDOW_WIDTH_IN_POINTS * SCALE,
        image_height=label_matrix.WINDOW_HEIGHT_IN_POINTS * SCALE,
        languages=LANGUAGES,
        minimum_text_heights=MINIMUM_TEXT_HEIGHTS,
        modes=modes,
    )


def main(argv: Sequence[str] | None = None, *, setup: SweepSetup | None = None) -> int:
    """Print the text height sweep summary as concise JSON."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.text_height",
        description="Sweep macOS Vision minimumTextHeight on the synthetic Retina label matrix.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS, help="measured runs per mode and height")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON (the default)")
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    selected = replace(setup if setup is not None else SweepSetup(), runs=options.runs)
    summary = run_sweep(selected)
    print(json.dumps(asdict(summary), ensure_ascii=False))

    return 0


def _validate_setup(window: SyntheticWindow, setup: SweepSetup) -> None:
    if setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if setup.runs < 1:
        raise ValueError("runs must be at least one")
    if not window.expected_labels:
        raise ValueError("expected_labels must not be empty")


def _measure_mode(window: SyntheticWindow, setup: SweepSetup, level: str) -> tuple[HeightResult, ...]:
    return tuple(_measure_height(window, setup, level, height) for height in MINIMUM_TEXT_HEIGHTS)


def _measure_height(window: SyntheticWindow, setup: SweepSetup, level: str,
                    minimum_text_height: float | None) -> HeightResult:
    settings = VisionSettings(level, LANGUAGES, minimum_text_height)
    _warm_up(window.image, setup, settings)
    found, timings_ms = _run_reads(window.image, setup, settings)
    evaluation = label_matrix.evaluate_labels(window.expected_labels, found)

    return HeightResult(
        minimum_text_height=minimum_text_height,
        exact_recall=evaluation.exact_recall,
        folded_recall=evaluation.folded_recall,
        unexpected_tokens=evaluation.unexpected_tokens,
        median_ms=_percentile(timings_ms, P50_PERCENT),
        p95_ms=_percentile(timings_ms, P95_PERCENT),
    )


def _warm_up(image: object, setup: SweepSetup, settings: VisionSettings) -> None:
    for _ in range(setup.warm_up_runs):
        setup.read(image, settings)


def _run_reads(image: object, setup: SweepSetup, settings: VisionSettings) -> tuple[list[Label], list[float]]:
    timings_ms: list[float] = []
    found: list[Label] = []
    for _ in range(setup.runs):
        started = time.perf_counter()
        found = setup.read(image, settings)
        timings_ms.append((time.perf_counter() - started) * 1000.0)

    return found, timings_ms


def _word_labels(candidate: _TextCandidate, text: str, max_words_per_line: int) -> list[Label]:
    words = text.split()
    if not 2 <= len(words) <= max_words_per_line:
        return []

    labels: list[Label] = []
    at = 0
    for word in words:
        start = text.index(word, at)
        at = start + len(word)
        if len(word) < 3:
            continue
        found = candidate.boundingBoxForRange_error_((start, len(word)), None)
        rectangle = found[0] if isinstance(found, tuple) else found
        if rectangle is not None:
            labels.append((word, _fraction_box(rectangle.boundingBox())))

    return labels


def _fraction_box(rectangle: _Rectangle) -> list[float]:
    x = float(rectangle.origin.x)
    y = float(rectangle.origin.y)
    width = float(rectangle.size.width)
    height = float(rectangle.size.height)

    return [x, 1.0 - y - height, width, height]


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


if __name__ == "__main__":
    raise SystemExit(main())
