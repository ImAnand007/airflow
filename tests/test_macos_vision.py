from __future__ import annotations

import base64
import hashlib
import json
import threading

import pytest

from benchmark import macos_vision
from benchmark.macos_vision import BenchmarkSetup, SyntheticWindow, measure_window, run_benchmark
from benchmark.retina import render_window
from runtime import look

BOX = [0.1, 0.1, 0.2, 0.1]


def picture_for(payload: bytes) -> look.Picture:
    encoded = base64.b64encode(payload).decode()

    return look.Picture(f"data:image/jpeg;base64,{encoded}", 1, 1512, 982, 1.0)


class FakeRecognizer:
    def __init__(self, found: list[tuple[str, list[float]]], ignore_first: int = 0) -> None:
        self.found = found
        self.ignore_first = ignore_first
        self.calls = 0
        self.images: list[object] = []
        self.levels: list[str] = []
        self.threads: list[threading.Thread] = []

    def __call__(self, image: object, level: str) -> list[tuple[str, list[float]]]:
        self.calls += 1
        self.images.append(image)
        self.levels.append(level)
        self.threads.append(threading.current_thread())
        if self.calls <= self.ignore_first:
            return [("Warmup", BOX)]

        return list(self.found)


class ChangingRecognizer(FakeRecognizer):
    def __call__(self, image: object, level: str) -> list[tuple[str, list[float]]]:
        self.calls += 1
        self.levels.append(level)

        return [("Send", BOX)] if self.calls == 1 else [("Enviar", BOX)]


class FakePreparer:
    def __init__(self, payloads: tuple[bytes, ...] = (b"picture",), picture_ms: float = 3.5) -> None:
        self.payloads = payloads
        self.picture_ms = picture_ms
        self.calls = 0
        self.images: list[object] = []
        self.frames: list[list[float]] = []
        self.shown: list[object] = []
        self.threads: list[threading.Thread] = []

    def __call__(self, image: object, window_frame: list[float], shown: object) -> tuple[look.Picture, float]:
        self.calls += 1
        self.images.append(image)
        self.frames.append(window_frame)
        self.shown.append(shown)
        self.threads.append(threading.current_thread())
        payload = self.payloads[(self.calls - 1) % len(self.payloads)]

        return picture_for(payload), self.picture_ms


def window_for(labels: tuple[str, ...] = ("Send", "Enviar")) -> SyntheticWindow:
    return SyntheticWindow(image=object(), bitmap=object(), expected_labels=labels)


def test_benchmark_reports_timings_accuracy_and_equal_digests() -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX), ("Enviar", BOX)], ignore_first=1)
    preparer = FakePreparer(picture_ms=3.5)
    setup = BenchmarkSetup(runs=3, warm_up_runs=1, window=window, recognize=recognizer, prepare=preparer)

    summary = run_benchmark(setup)

    assert (summary.warm_up_runs, summary.measured_runs) == (1, 3)
    assert (summary.level, summary.font_size_in_points, summary.contrast) == ("accurate", 17, "light")
    assert summary.image_width == 3024 and summary.image_height == 1964
    assert (summary.picture_width, summary.picture_height) == (1512, 982)
    assert summary.languages == ("es-ES", "en-US")
    assert summary.expected_labels == ("Send", "Enviar")
    assert summary.recognized_labels == ("Send", "Enviar")
    assert summary.parallel_recognized_labels == ("Send", "Enviar")
    assert summary.recognized_labels_equal is True
    assert summary.missing_labels == ()
    assert (summary.matched_label_count, summary.expected_label_count) == (2, 2)
    assert summary.label_accuracy == 1.0
    assert summary.sequential_p50_ms >= 0 and summary.sequential_p95_ms >= summary.sequential_p50_ms
    assert summary.parallel_p50_ms >= 0 and summary.parallel_p95_ms >= summary.parallel_p50_ms
    assert summary.ocr_p50_ms >= 0 and summary.ocr_p95_ms >= summary.ocr_p50_ms
    assert summary.picture_preparation_p50_ms == 3.5
    assert summary.picture_preparation_p95_ms == 3.5
    assert summary.sequential_digest == hashlib.sha256(b"picture").hexdigest()
    assert summary.parallel_digest == summary.sequential_digest
    assert summary.digests_equal is True


def test_warmup_runs_stay_out_of_the_measured_repetitions() -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX), ("Enviar", BOX)], ignore_first=1)
    preparer = FakePreparer()
    setup = BenchmarkSetup(runs=3, warm_up_runs=1, window=window, recognize=recognizer, prepare=preparer)

    summary = run_benchmark(setup)

    assert recognizer.calls == preparer.calls == 2 * setup.runs + setup.warm_up_runs
    assert "Warmup" not in summary.recognized_labels
    assert summary.label_accuracy == 1.0


def test_measurement_uses_the_synthetic_image_and_whole_window_frame() -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX)])
    preparer = FakePreparer()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window, recognize=recognizer, prepare=preparer)

    measure_window(window, setup)

    assert all(image is window.image for image in preparer.images)
    assert all(image is window.image for image in recognizer.images)
    assert all(frame == [0.0, 0.0, 1512.0, 982.0] for frame in preparer.frames)
    assert all(shown.frame == [0.0, 0.0, 1512.0, 982.0] for shown in preparer.shown)


def test_parallel_measurement_prepares_on_a_worker_while_ocr_runs_on_the_caller() -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX)])
    preparer = FakePreparer()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window, recognize=recognizer, prepare=preparer)

    measure_window(window, setup)

    assert len(preparer.threads) == len(recognizer.threads) == 2
    assert preparer.threads[0] is threading.main_thread()
    assert preparer.threads[1] is not threading.main_thread()
    assert preparer.threads[1].name.startswith("picture-prepare")
    assert all(thread is threading.main_thread() for thread in recognizer.threads)


def test_missing_expected_labels_are_counted_in_the_accuracy() -> None:
    window = window_for(("Send", "Enviar"))
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window,
                           recognize=FakeRecognizer([("Send", BOX)]), prepare=FakePreparer())

    summary = measure_window(window, setup)

    assert summary.recognized_labels == ("Send",)
    assert summary.missing_labels == ("Enviar",)
    assert (summary.matched_label_count, summary.expected_label_count) == (1, 2)
    assert summary.label_accuracy == 0.5


def test_summary_reports_when_sequential_and_parallel_images_differ() -> None:
    window = window_for()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window,
                           recognize=FakeRecognizer([("Send", BOX), ("Enviar", BOX)]),
                           prepare=FakePreparer(payloads=(b"sequential", b"parallel")))

    summary = measure_window(window, setup)

    assert summary.sequential_digest == hashlib.sha256(b"sequential").hexdigest()
    assert summary.parallel_digest == hashlib.sha256(b"parallel").hexdigest()
    assert summary.digests_equal is False


def test_selected_recognition_level_is_passed_to_every_ocr_call() -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX), ("Enviar", BOX)])
    setup = BenchmarkSetup(runs=2, warm_up_runs=1, window=window, level="fast",
                           recognize=recognizer, prepare=FakePreparer())

    summary = measure_window(window, setup)

    assert summary.level == "fast"
    assert len(recognizer.levels) == 2 * setup.runs + setup.warm_up_runs
    assert set(recognizer.levels) == {"fast"}


def test_parallel_label_comparison_reports_when_paths_disagree() -> None:
    window = window_for(("Send", "Enviar"))
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window,
                           recognize=ChangingRecognizer([]), prepare=FakePreparer())

    summary = measure_window(window, setup)

    assert summary.recognized_labels == ("Send",) and summary.parallel_recognized_labels == ("Enviar",)
    assert summary.recognized_labels_equal is False
    assert summary.missing_labels == ("Enviar",)


@pytest.mark.parametrize("runs,warm_up_runs", [(0, 0), (1, -1)])
def test_invalid_run_counts_are_rejected(runs: int, warm_up_runs: int) -> None:
    window = window_for()
    setup = BenchmarkSetup(runs=runs, warm_up_runs=warm_up_runs, window=window,
                           recognize=FakeRecognizer([]), prepare=FakePreparer())

    with pytest.raises(ValueError):
        measure_window(window, setup)


@pytest.mark.parametrize("level,font_size,contrast",
                         [("turbo", 17, "light"), ("accurate", 10, "light"),
                          ("accurate", 41, "light"), ("accurate", 17, "sepia")])
def test_invalid_recognition_options_are_rejected(level: str, font_size: int, contrast: str) -> None:
    window = window_for()
    recognizer = FakeRecognizer([])
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window, recognize=recognizer,
                           prepare=FakePreparer(), level=level, font_size_in_points=font_size, contrast=contrast)

    with pytest.raises(ValueError):
        measure_window(window, setup)

    assert recognizer.calls == 0


@pytest.mark.parametrize("font_size,contrast", [(10, "light"), (41, "light"), (17, "sepia")])
def test_render_window_rejects_unsupported_font_size_or_contrast(font_size: int, contrast: str) -> None:
    with pytest.raises(ValueError):
        render_window(font_size, contrast)


def test_cli_prints_json_summary(capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for()
    setup = BenchmarkSetup(window=window, warm_up_runs=0,
                           recognize=FakeRecognizer([("Send", BOX), ("Enviar", BOX)]), prepare=FakePreparer())

    status = macos_vision.main(["--runs", "2", "--json"], setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 2
    assert report["warm_up_runs"] == 0
    assert report["label_accuracy"] == 1.0
    assert report["digests_equal"] is True
    assert report["languages"] == ["es-ES", "en-US"]
    assert (report["level"], report["font_size_in_points"], report["contrast"]) == ("accurate", 17, "light")
    assert report["parallel_recognized_labels"] == ["Send", "Enviar"]
    assert report["recognized_labels_equal"] is True
    for name in ("sequential", "parallel", "ocr", "picture_preparation"):
        assert f"{name}_p50_ms" in report and f"{name}_p95_ms" in report


def test_cli_emits_selected_level_font_size_and_dark_contrast(capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for()
    recognizer = FakeRecognizer([("Send", BOX), ("Enviar", BOX)])
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window, recognize=recognizer, prepare=FakePreparer())

    status = macos_vision.main(["--runs", "1", "--level", "fast", "--font-size", "24", "--dark", "--json"], setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["level"], report["font_size_in_points"], report["contrast"]) == ("fast", 24, "dark")
    assert report["parallel_recognized_labels"] == ["Send", "Enviar"]
    assert report["recognized_labels_equal"] is True
    assert report["digests_equal"] is True
    assert recognizer.levels == ["fast", "fast"]


def test_cli_runs_with_default_options(capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window,
                           recognize=FakeRecognizer([("Send", BOX), ("Enviar", BOX)]), prepare=FakePreparer())

    status = macos_vision.main([], setup=setup)

    assert status == 0
    output = capsys.readouterr().out
    assert "level accurate" in output and "font 17 pt" in output and "contrast light" in output
    assert "sequential and parallel labels equal: True" in output
    assert "image digests equal: True" in output


@pytest.mark.parametrize("font_size", [10, 41])
def test_cli_rejects_font_size_outside_supported_range(font_size: int) -> None:
    window = window_for()
    recognizer = FakeRecognizer([])
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, window=window, recognize=recognizer, prepare=FakePreparer())

    with pytest.raises(SystemExit):
        macos_vision.main(["--runs", "1", "--font-size", str(font_size)], setup=setup)

    assert recognizer.calls == 0


def test_cli_rejects_zero_runs_before_measuring() -> None:
    window = window_for()
    setup = BenchmarkSetup(window=window, recognize=FakeRecognizer([]), prepare=FakePreparer())

    with pytest.raises(SystemExit):
        macos_vision.main(["--runs", "0", "--json"], setup=setup)
