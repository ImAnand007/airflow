from __future__ import annotations

import json
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from benchmark import pointer_metrics, pointer_scale
from benchmark.pointer_scene import Frame, Scene

SCENE = (
    (0.0, 0.0, 100.0, 100.0),
    (244, 246, 250),
    (("header", (0.0, 0.0, 100.0, 10.0), (208, 220, 236)),),
    (("top_left", (10.0, 10.0, 10.0, 10.0), (220, 44, 44)),),
    (("Save", (10.0, 50.0), 8.0, (20, 20, 20)),),
)


def painted_image() -> Image.Image:
    image = Image.new("RGB", (100, 100), (244, 246, 250))
    pen = ImageDraw.Draw(image)
    pen.rectangle((10, 10, 20, 20), fill=(220, 44, 44))
    pen.rectangle((10, 42, 34, 50), fill=(20, 20, 20))

    return image


def summary_from_fakes() -> pointer_scale.BenchmarkSummary:
    picture = painted_image()
    setup = pointer_scale.ScaleSetup(
        runs=1,
        warm_up_runs=0,
        scene=SCENE,
        current=lambda image, window, side: picture,
        direct=lambda image, size: picture.copy(),
        build_image=lambda scene, scale: object(),
    )

    return pointer_scale.measure_benchmark(setup)


def test_fitted_window_size_matches_pointer_fit_for_the_target_window() -> None:
    window = (0.0, 0.0, 1512.0, 982.0)

    assert pointer_scale.fitted_window_size(window, 1024) == (1024, 665)
    assert pointer_scale.fitted_window_size((0.0, 0.0, 400.0, 300.0), 1024) == (400, 300)


def test_fitted_window_size_rejects_a_non_positive_side() -> None:
    with pytest.raises(ValueError):
        pointer_scale.fitted_window_size(SCENE[0], 0)


def test_benchmark_scene_has_small_text_and_markers_inside_the_window() -> None:
    scene = pointer_scale.benchmark_scene()

    assert scene[0] == (0.0, 0.0, 1512.0, 982.0)
    assert scene[4] == pointer_scale.SMALL_TEXT_LABELS
    assert scene[4] and all(label[2] <= 11.0 for label in scene[4])
    pointer_scale.pointer_pixels.validate_scene(scene)


def test_compare_quality_reports_matching_markers_and_small_text() -> None:
    current = painted_image()

    quality = pointer_metrics.compare_quality(current, current.copy(), SCENE)

    assert quality.orientation_matches
    assert quality.marker_checks[0].matches
    assert quality.small_text_checks[0].matches
    assert quality.small_text_matches
    assert quality.difference_overall == 0.0


def test_compare_quality_flags_flipped_orientation() -> None:
    current = painted_image()
    direct = current.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    quality = pointer_metrics.compare_quality(current, direct, SCENE)

    assert not quality.orientation_matches
    assert not quality.marker_checks[0].matches
    assert quality.difference_overall > 0


def test_compare_quality_flags_missing_small_text() -> None:
    current = painted_image()
    direct = Image.new("RGB", (100, 100), (244, 246, 250))
    ImageDraw.Draw(direct).rectangle((10, 10, 20, 20), fill=(220, 44, 44))

    quality = pointer_metrics.compare_quality(current, direct, SCENE)

    assert quality.orientation_matches
    assert not quality.small_text_matches
    assert quality.small_text_checks[0].direct_contrast == 0.0


def test_compare_quality_rejects_images_of_different_sizes() -> None:
    with pytest.raises(ValueError):
        pointer_metrics.compare_quality(
            Image.new("RGB", (10, 10)), Image.new("RGB", (11, 10)), SCENE
        )


class RecordingPreparers:
    def __init__(self, picture: Image.Image) -> None:
        self.calls: list[tuple[str, object]] = []
        self.picture = picture

    def build_image(self, scene: Scene, scale: int) -> object:
        self.calls.append(("build", scale))
        return object()

    def current(self, image: object, window: Frame, side: int) -> Image.Image:
        self.calls.append(("current", side))
        return self.picture

    def direct(self, image: object, size: tuple[int, int]) -> Image.Image:
        self.calls.append(("direct", size))
        return self.picture.copy()


def test_measure_benchmark_alternates_order_after_warm_up_and_builds_at_retina_scale() -> None:
    recorder = RecordingPreparers(painted_image())
    setup = pointer_scale.ScaleSetup(
        runs=2,
        warm_up_runs=1,
        scene=SCENE,
        current=recorder.current,
        direct=recorder.direct,
        build_image=recorder.build_image,
    )

    summary = pointer_scale.measure_benchmark(setup)

    assert recorder.calls == [
        ("build", 2),
        ("current", 1024),
        ("direct", (100, 100)),
        ("current", 1024),
        ("direct", (100, 100)),
        ("direct", (100, 100)),
        ("current", 1024),
    ]
    assert summary.measured_runs == 2
    assert summary.warm_up_runs == 1
    assert summary.source_scale == 2
    assert summary.source_width == 200
    assert summary.source_height == 200
    assert summary.size_matches
    assert summary.orientation_matches
    assert summary.small_text_matches


class FakeQuartz:
    kCGImageAlphaNoneSkipFirst = 1
    kCGBitmapByteOrder32Little = 2
    kCGInterpolationHigh = 3

    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.pixels = bytes([4, 3, 2, 0, 8, 7, 6, 0])

    def CGColorSpaceCreateDeviceRGB(self) -> object:
        return "space"

    def CGBitmapContextCreate(self, data: object, width: int, height: int, bits: int,
                              bytes_per_row: int, space: object, info: int) -> object:
        self.calls.append(("context", (width, height, bits, bytes_per_row, info)))
        return object()

    def CGContextSetInterpolationQuality(self, context: object, quality: object) -> None:
        self.calls.append(("quality", quality))

    def CGContextDrawImage(self, context: object, rect: object, image: object) -> None:
        self.calls.append(("draw", rect))

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> tuple[float, float, float, float]:
        return x, y, width, height

    def CGBitmapContextCreateImage(self, context: object) -> object:
        return "scaled"

    def CGImageGetWidth(self, image: object) -> int:
        return 2

    def CGImageGetHeight(self, image: object) -> int:
        return 1

    def CGImageGetBytesPerRow(self, image: object) -> int:
        return 8

    def CGImageGetDataProvider(self, image: object) -> object:
        return "provider"

    def CGDataProviderCopyData(self, provider: object) -> bytes:
        return self.pixels


def test_direct_picture_draws_the_whole_window_into_the_resized_context() -> None:
    quartz = FakeQuartz()
    source = object()

    picture = pointer_scale.direct_picture(source, (2, 1), graphics=quartz)

    assert picture.size == (2, 1)
    assert picture.getpixel((0, 0)) == (2, 3, 4)
    assert picture.getpixel((1, 0)) == (6, 7, 8)
    assert ("context", (2, 1, 8, 8, 3)) in quartz.calls
    assert ("quality", FakeQuartz.kCGInterpolationHigh) in quartz.calls
    assert ("draw", (0, 0, 2, 1)) in quartz.calls


def test_direct_picture_rejects_an_empty_target_size() -> None:
    with pytest.raises(ValueError):
        pointer_scale.direct_picture(object(), (0, 1), graphics=FakeQuartz())


def test_cli_runs_with_requested_counts_and_prints_json(capsys) -> None:
    received: list[tuple[int, int]] = []

    def run(options: tuple[int, int]) -> pointer_scale.BenchmarkSummary:
        received.append(options)
        return summary_from_fakes()

    status = pointer_scale.main(["--runs", "3", "--warm-up", "1"], run=run)

    assert status == 0
    assert received == [(3, 1)]
    json.loads(capsys.readouterr().out)


def test_cli_rejects_invalid_run_counts_before_running(capsys) -> None:
    received: list[tuple[int, int]] = []

    def run(options: tuple[int, int]) -> pointer_scale.BenchmarkSummary:
        received.append(options)
        return summary_from_fakes()

    with pytest.raises(SystemExit) as raised:
        pointer_scale.main(["--runs", "0"], run=run)

    assert raised.value.code == 2
    assert received == []
    assert capsys.readouterr().out == ""


def test_cli_returns_nonzero_when_markers_or_size_do_not_match(capsys) -> None:
    mismatched = replace(summary_from_fakes(), size_matches=False)

    status = pointer_scale.main(["--runs", "1", "--warm-up", "0"], run=lambda options: mismatched)

    assert status == 1
    json.loads(capsys.readouterr().out)
