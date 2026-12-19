from __future__ import annotations

import json

import pytest
from PIL import Image

from benchmark import pointer_pixels


def painted_markers() -> Image.Image:
    image = Image.new("RGB", (640, 400), (255, 255, 255))
    for _, frame, color in pointer_pixels.SCENE[3]:
        across = round(frame[0] + frame[2] / 2)
        down = round(frame[1] + frame[3] / 2)
        image.putpixel((across, down), color)
    return image


def test_summarize_timings_reports_count_median_and_nearest_rank_p95() -> None:
    assert pointer_pixels.summarize_timings([5.0, 1.0, 3.0, 2.0, 4.0]) == (5, 3.0, 5.0)
    assert pointer_pixels.summarize_timings([2.5]) == (1, 2.5, 2.5)
    assert pointer_pixels.summarize_timings([1.0, 2.0, 3.0, 4.0]) == (4, 2.5, 4.0)


@pytest.mark.parametrize("values", [[], [-0.1], [float("nan")], [float("inf")], [True], ["2"]])
def test_summarize_timings_rejects_missing_or_invalid_measurements(values: list[object]) -> None:
    with pytest.raises(ValueError):
        pointer_pixels.summarize_timings(values)


def test_speedup_of_compares_reference_time_with_candidate_time() -> None:
    assert pointer_pixels.speedup_of(12.0, 3.0) == 4.0
    assert pointer_pixels.speedup_of(3.0, 4.0) == 0.75
    assert pointer_pixels.speedup_of(0.0, 2.0) == 0.0


@pytest.mark.parametrize("reference, candidate", [(-1.0, 2.0), (1.0, 0.0), (1.0, -1.0),
                                                  (float("nan"), 1.0), (1.0, float("inf")), (True, 1.0)])
def test_speedup_of_rejects_invalid_timings(reference: object, candidate: object) -> None:
    with pytest.raises(ValueError):
        pointer_pixels.speedup_of(reference, candidate)


def test_mean_absolute_channel_difference_reports_each_channel_and_overall() -> None:
    first = Image.new("RGB", (2, 1))
    first.putdata([(10, 20, 30), (50, 60, 70)])
    second = Image.new("RGB", (2, 1))
    second.putdata([(14, 18, 40), (40, 80, 70)])

    assert pointer_pixels.mean_absolute_channel_difference(first, second) == (7.0, 11.0, 5.0, 7.667)


def test_mean_absolute_channel_difference_rejects_different_sizes_and_modes() -> None:
    rgb = Image.new("RGB", (2, 2), "white")

    with pytest.raises(ValueError):
        pointer_pixels.mean_absolute_channel_difference(rgb, Image.new("RGB", (3, 2), "white"))
    with pytest.raises(ValueError):
        pointer_pixels.mean_absolute_channel_difference(rgb, Image.new("RGBA", (2, 2), "white"))


def test_scene_has_off_center_markers_and_mixed_bilingual_labels() -> None:
    window, background, shapes, markers, labels = pointer_pixels.SCENE
    window_center = (window[0] + window[2] / 2, window[1] + window[3] / 2)

    assert pointer_pixels.SCALES == (1, 2)
    assert shapes and markers and labels and background != markers[0][2]
    assert len({color for _, _, color in markers}) == len(markers)
    assert all((frame[0] + frame[2] / 2, frame[1] + frame[3] / 2) != window_center for _, frame, _ in markers)
    texts = " ".join(label[0] for label in labels)
    assert "Send" in texts and "Enviar" in texts
    assert "Configuración" in texts and "¿Qué es esto?" in texts
    pointer_pixels.validate_scene(pointer_pixels.SCENE)


def test_validate_scene_rejects_a_shape_outside_the_window() -> None:
    base = pointer_pixels.SCENE
    shapes = (("outside", (620.0, 0.0, 40.0, 10.0), (1, 2, 3)),)

    with pytest.raises(ValueError):
        pointer_pixels.validate_scene((base[0], base[1], shapes, base[3], base[4]))


def test_validate_scene_rejects_invalid_colors_duplicate_markers_and_labels() -> None:
    window, background, shapes, markers, labels = pointer_pixels.SCENE
    scenes = (
        (window, (300, 0, 0), shapes, markers, labels),
        (window, background, shapes, (markers[0], markers[0]), labels),
        (window, background, shapes, markers, (("", (20.0, 20.0), 12.0, (0, 0, 0)),)),
        (window, background, shapes, markers, (("Save", (700.0, 20.0), 12.0, (0, 0, 0)),)),
    )

    for scene in scenes:
        with pytest.raises(ValueError):
            pointer_pixels.validate_scene(scene)


def test_compare_markers_accepts_matching_pictures_and_flags_flipped_orientation() -> None:
    reference = painted_markers()
    candidate = reference.copy()
    upright = pointer_pixels.compare_markers(reference, candidate, pointer_pixels.SCENE)

    assert all(check.matches for check in upright)
    assert all(check.reference_color == check.expected_color for check in upright)
    assert all(check.candidate_color == check.expected_color for check in upright)

    flipped = reference.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    checks = pointer_pixels.compare_markers(reference, flipped, pointer_pixels.SCENE)

    assert not all(check.matches for check in checks)
    assert not checks[0].matches


def test_validate_frame_accepts_lists_and_returns_floats() -> None:
    assert pointer_pixels.validate_frame([10, 20, 30, 40]) == (10.0, 20.0, 30.0, 40.0)


@pytest.mark.parametrize("frame", [[1, 2, 3], [1, 2, 3, 4, 5], [0, 0, 0, 10], [0, 0, 10, -1],
                                    [float("nan"), 0, 10, 10], [0, 0, float("inf"), 10],
                                    [0, 0, True, 10], ["0", 0, 10, 10], None, "1234"])
def test_validate_frame_rejects_malformed_or_empty_frames(frame: object) -> None:
    with pytest.raises(ValueError):
        pointer_pixels.validate_frame(frame)


def test_validate_color_accepts_channels_and_rejects_invalid_values() -> None:
    assert pointer_pixels.validate_color([1, 2, 255]) == (1, 2, 255)
    for color in ((0, 0), (256, 0, 0), (-1, 0, 0), (1.0, 0, 0), (True, 0, 0), ["1", 0, 0]):
        with pytest.raises(ValueError):
            pointer_pixels.validate_color(color)


@pytest.mark.parametrize("runs, warm_up_runs, expected",
                         [(1, 0, (1, 0)), (20, 3, (20, 3)), (0, 0, None), (1, -1, None), (True, 0, None),
                          (1, True, None), ("3", 0, None), (1, 1.5, None), (1, None, None)])
def test_validate_run_options_checks_both_counts(runs: object, warm_up_runs: object,
                                                 expected: tuple[int, int] | None) -> None:
    if expected is None:
        with pytest.raises(ValueError):
            pointer_pixels.validate_run_options(runs, warm_up_runs)
    else:
        assert pointer_pixels.validate_run_options(runs, warm_up_runs) == expected


def test_cli_rejects_invalid_run_counts_before_rendering() -> None:
    with pytest.raises(SystemExit):
        pointer_pixels.main(["--runs", "0"])


def summary_with(marker_matches: bool = True,
                 size_matches: bool = True) -> pointer_pixels.BenchmarkSummary:
    check = pointer_pixels.MarkerCheck("top_left", (220, 44, 44), (220, 44, 44), (220, 44, 44), marker_matches)
    case = pointer_pixels.ScaleSummary(
        1, (640, 400), (640, 400), size_matches, marker_matches, (check,),
        0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0,
    )
    return pointer_pixels.BenchmarkSummary(1, 0, (1,), ("Send",), (case,))


def test_candidate_image_uses_the_production_pointer_path_for_an_already_sized_picture() -> None:
    picture = Image.new("RGB", (640, 400), "white")

    assert pointer_pixels.candidate_image(picture, (0.0, 0.0, 640.0, 400.0)) is picture


def test_candidate_image_resizes_a_picture_to_the_logical_window_size() -> None:
    picture = Image.new("RGB", (1280, 800), "white")

    fitted = pointer_pixels.candidate_image(picture, (0.0, 0.0, 640.0, 400.0))

    assert fitted is not picture
    assert fitted.size == (640, 400)


def test_candidate_image_fails_clearly_when_no_picture_is_produced() -> None:
    picture = Image.new("RGB", (640, 400), "white")

    with pytest.raises(RuntimeError):
        pointer_pixels.candidate_image(picture, (0.0, 0.0, 0.0, 400.0))


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_require_platform_host_rejects_other_platforms_clearly(platform: str) -> None:
    with pytest.raises(RuntimeError) as raised:
        pointer_pixels.require_platform_host(platform)

    assert "macOS" in str(raised.value)


def test_scene_for_size_keeps_the_default_scene_and_scales_a_realistic_window() -> None:
    assert pointer_pixels.scene_for_size(640, 400) is pointer_pixels.SCENE
    window, background, shapes, markers, labels = pointer_pixels.scene_for_size(1440, 900)

    assert window == (0.0, 0.0, 1440.0, 900.0)
    assert background == pointer_pixels.BACKGROUND_COLOR
    assert len(shapes) == len(pointer_pixels.SHAPES)
    assert len(markers) == len(pointer_pixels.MARKERS)
    assert len(labels) == len(pointer_pixels.LABELS)
    assert markers[0][1] == (81.0, 63.0, 36.0, 27.0)
    assert labels[0][1] == (423.0, 99.0)
    pointer_pixels.validate_scene((window, background, shapes, markers, labels))


@pytest.mark.parametrize("width, height", [(641, 400), (800, 600), (1440, 900), (1, 1)])
def test_scene_for_size_scales_the_scene_to_fit_the_window(width: int, height: int) -> None:
    scene = pointer_pixels.scene_for_size(width, height)

    assert scene[0] == (0.0, 0.0, float(width), float(height))
    pointer_pixels.validate_scene(scene)


@pytest.mark.parametrize("width, height", [(0, 400), (640, 0), (-1, 400), (True, 400), (640, 400.0), ("640", 400)])
def test_scene_for_size_rejects_invalid_window_dimensions(width: object, height: object) -> None:
    with pytest.raises(ValueError):
        pointer_pixels.scene_for_size(width, height)


def test_cli_rejects_invalid_window_dimensions_before_rendering() -> None:
    for arguments in (["--width", "0"], ["--height", "-1"], ["--width", "640.5"]):
        with pytest.raises(SystemExit):
            pointer_pixels.main(arguments)


def test_cli_keeps_the_640_by_400_window_by_default(capsys) -> None:
    received = []

    def run(options: pointer_pixels.RunOptions, scene: pointer_pixels.Scene) -> pointer_pixels.BenchmarkSummary:
        received.append((options, scene[0]))
        return summary_with()

    assert pointer_pixels.main(["--runs", "1", "--warm-up", "0"], run=run) == 0
    assert received == [((1, 0), (0.0, 0.0, 640.0, 400.0))]
    json.loads(capsys.readouterr().out)


def test_cli_measurements_use_the_requested_logical_window_size(capsys) -> None:
    received = []

    def run(options: pointer_pixels.RunOptions, scene: pointer_pixels.Scene) -> pointer_pixels.BenchmarkSummary:
        received.append((options, scene[0]))
        return summary_with()

    status = pointer_pixels.main(["--runs", "3", "--warm-up", "1", "--width", "1440", "--height", "900"], run=run)

    assert status == 0
    assert received == [((3, 1), (0.0, 0.0, 1440.0, 900.0))]
    json.loads(capsys.readouterr().out)


def test_cli_measurements_use_a_1512_by_982_logical_window(capsys) -> None:
    received = []

    def run(options: pointer_pixels.RunOptions, scene: pointer_pixels.Scene) -> pointer_pixels.BenchmarkSummary:
        received.append((options, scene[0]))
        pointer_pixels.validate_scene(scene)
        return summary_with()

    status = pointer_pixels.main(["--width", "1512", "--height", "982"], run=run)

    assert status == 0
    assert received == [((pointer_pixels.MEASURED_RUNS, pointer_pixels.WARM_UP_RUNS),
                         (0.0, 0.0, 1512.0, 982.0))]
    json.loads(capsys.readouterr().out)


def test_cli_returns_zero_when_markers_and_sizes_match(capsys) -> None:
    status = pointer_pixels.main(["--runs", "1", "--warm-up", "0"], run=lambda *args: summary_with())

    assert status == 0
    assert json.loads(capsys.readouterr().out)["measured_runs"] == 1


def test_cli_returns_nonzero_when_marker_checks_fail(capsys) -> None:
    status = pointer_pixels.main(["--runs", "1", "--warm-up", "0"],
                                 run=lambda *args: summary_with(marker_matches=False))

    assert status == 1
    json.loads(capsys.readouterr().out)


def test_cli_returns_nonzero_when_sizes_do_not_match(capsys) -> None:
    status = pointer_pixels.main(["--runs", "1", "--warm-up", "0"],
                                 run=lambda *args: summary_with(size_matches=False))

    assert status == 1
    json.loads(capsys.readouterr().out)


def test_cli_returns_nonzero_when_no_scale_was_measured(capsys) -> None:
    summary = pointer_pixels.BenchmarkSummary(1, 0, (), (), ())

    assert pointer_pixels.main(["--runs", "1", "--warm-up", "0"], run=lambda *args: summary) == 1
    json.loads(capsys.readouterr().out)


def test_cli_reports_an_unavailable_platform_clearly_on_stderr(capsys) -> None:
    def run(options: pointer_pixels.RunOptions, scene: pointer_pixels.Scene) -> pointer_pixels.BenchmarkSummary:
        raise RuntimeError("the pointer pixel benchmark needs the macOS platform host")

    with pytest.raises(SystemExit) as raised:
        pointer_pixels.main(["--runs", "1", "--warm-up", "0"], run=run)

    assert raised.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "macOS platform host" in captured.err
