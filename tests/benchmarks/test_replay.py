from __future__ import annotations

import json
from dataclasses import asdict, replace

import pytest
from PIL import Image, ImageDraw

from benchmark.streaming import Sample, Scene, make_scenes
from benchmark.streaming.cadence import compare_gap, observed
from benchmark.streaming.replay import (
    CONTROLS,
    ControlMetrics,
    build_report,
    eligible_scenes,
    evaluate_control,
    is_initially_available,
    main,
)

TARGET = (1, 1, 7, 5)
BRIGHT = (220, 220, 180)
DARK = (90, 95, 105)
BACKGROUND = (30, 35, 41)


def _image(target_fill: tuple[int, int, int], marker: int | None = None) -> Image.Image:
    image = Image.new("RGB", (8, 6), BACKGROUND)
    pen = ImageDraw.Draw(image)
    pen.rectangle([1, 1, 6, 4], fill=target_fill)
    if marker is not None:
        pen.point((0, 0), fill=(marker, marker, marker))
    return image


def _sample(
    milliseconds: int,
    target_fill: tuple[int, int, int] = BRIGHT,
    marker: int | None = None,
) -> Sample:
    return Sample(
        milliseconds=milliseconds,
        image=_image(target_fill, marker),
        target=TARGET,
        available=target_fill == BRIGHT,
        running=True,
        settled=True,
    )


def test_only_initially_available_episodes_are_benchmarked() -> None:
    scenes = make_scenes(0)

    assert [scene.name for scene in eligible_scenes(0)] == [
        "transient-popup",
        "sustained-popup",
        "target-vanishing",
        "unrelated-animation",
        "unchanged",
    ]
    assert is_initially_available(scenes[0])
    assert not is_initially_available(make_scenes(0)[3])


def test_target_compare_suppresses_observed_stale_target_pixels() -> None:
    scene = Scene(
        "stale",
        (
            _sample(0, BRIGHT),
            _sample(100, DARK),
            _sample(200, DARK),
        ),
    )

    unconditional = evaluate_control(scene, 100, "unconditional")
    compare = evaluate_control(scene, 100, "target_pixel_compare")
    latched = evaluate_control(scene, 100, "latched_region_change")

    assert (unconditional.correct_dispatches, unconditional.unsafe_dispatches) == (1, 2)
    assert compare.correct_dispatches == 1
    assert compare.unsafe_dispatches == 0
    assert compare.safe_suppressions == 2
    assert compare.missed_valid == 0
    assert latched.unsafe_dispatches == 0
    assert latched.safe_suppressions == 2


def test_latched_region_suppression_never_recovers_after_unrelated_change() -> None:
    scene = Scene(
        "animation",
        (
            _sample(0, marker=20),
            _sample(100, marker=120),
            _sample(200, marker=20),
        ),
    )

    compare = evaluate_control(scene, 100, "target_pixel_compare")
    latched = evaluate_control(scene, 100, "latched_region_change")

    assert compare.correct_dispatches == 3
    assert compare.missed_valid == 0
    assert latched.correct_dispatches == 1
    assert latched.missed_valid == 2


def test_target_compare_resumes_only_when_observed_target_returns() -> None:
    scene = Scene(
        "recovery",
        (
            _sample(0, BRIGHT),
            _sample(100, DARK),
            _sample(200, BRIGHT),
        ),
    )

    compare = evaluate_control(scene, 100, "target_pixel_compare")
    latched = evaluate_control(scene, 100, "latched_region_change")

    assert compare.correct_dispatches == 2
    assert compare.unsafe_dispatches == 0
    assert compare.missed_valid == 0
    assert compare.safe_suppressions == 1
    assert latched.correct_dispatches == 1
    assert latched.missed_valid == 1


def test_unobserved_transient_popup_is_not_counted_as_noticed_recovery() -> None:
    transient = make_scenes(0)[0]
    observations = observed(transient, 1000)

    assert [sample.milliseconds for sample in observations] == [0]
    assert compare_gap([transient], 1000).event_recall == 0
    compare = evaluate_control(transient, 1000, "target_pixel_compare")
    unconditional = evaluate_control(transient, 1000, "unconditional")

    assert compare.correct_dispatches == unconditional.correct_dispatches
    assert compare.unsafe_dispatches == unconditional.unsafe_dispatches
    assert compare.missed_valid == compare.safe_suppressions == 0
    assert compare.unsafe_dispatches > 0


def test_running_false_cancels_every_control_before_scoring() -> None:
    scene = Scene(
        "stop",
        (
            _sample(0, BRIGHT),
            replace(_sample(100, DARK), running=False),
            replace(_sample(200, DARK), running=False),
        ),
    )

    for control in CONTROLS:
        tally = evaluate_control(scene, 100, control)

        assert tally.stopped_deadlines == 2
        assert tally.available_deadlines == 1
        assert tally.unavailable_deadlines == 0
        assert tally.correct_dispatches == 1
        assert tally.unsafe_dispatches == 0
        assert tally.total_deadlines == 3


def test_report_is_deterministic_and_aggregates_cadence_and_controls() -> None:
    first = build_report(seed_count=3)
    second = build_report(seed_count=3)

    assert first == second
    assert json.loads(json.dumps(asdict(first))) == json.loads(json.dumps(asdict(second)))
    assert first.kind == "offline-timing-control-ablation"
    assert "never dispatched" in first.note
    assert first.seed_count == 3
    assert first.episodes == 15
    assert [aggregate.gap_in_ms for aggregate in first.cadence] == [1000, 100]
    source = first.cadence[0]
    continuous = first.cadence[1]
    assert source.source_frames == continuous.source_frames == 450
    assert source.transitions == continuous.transitions == 12
    assert continuous.event_recall == 12
    assert source.event_recall < continuous.event_recall
    assert source.observed_frames < continuous.observed_frames
    assert continuous.mean_delay_in_ms == 0.0
    assert source.max_delay_in_ms is not None
    assert len(first.controls) == 6
    assert all(isinstance(metric, ControlMetrics) for metric in first.controls)
    for metric in first.controls:
        assert metric.correct_dispatches + metric.missed_valid == metric.available_deadlines
        assert metric.unsafe_dispatches + metric.safe_suppressions == metric.unavailable_deadlines
        assert (
            metric.total_deadlines
            == metric.stopped_deadlines + metric.available_deadlines + metric.unavailable_deadlines
        )


def test_continuous_target_compare_matches_ground_truth_on_available_episodes() -> None:
    metrics = [
        metric
        for metric in build_report(seed_count=5).controls
        if metric.gap_in_ms == 100 and metric.control == "target_pixel_compare"
    ]

    assert len(metrics) == 1
    assert metrics[0].unsafe_dispatches == 0
    assert metrics[0].missed_valid == 0
    assert metrics[0].correct_dispatches == metrics[0].available_deadlines
    assert metrics[0].stopped_deadlines > 0


def test_main_prints_repeatable_json_for_sixty_seeds_and_both_gaps(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main() == 0
    first = json.loads(capsys.readouterr().out)
    assert main() == 0
    second = json.loads(capsys.readouterr().out)

    assert first == second
    assert first["seed_count"] == 60
    assert first["episodes"] == 300
    assert first["gaps_in_ms"] == [1000, 100]
    assert [cadence["event_recall"] for cadence in first["cadence"]] == [114, 240]
    assert [cadence["observed_frames"] for cadence in first["cadence"]] == [530, 2280]
    assert {control["gap_in_ms"] for control in first["controls"]} == {1000, 100}
    assert {control["control"] for control in first["controls"]} == set(CONTROLS)


def test_evaluate_control_rejects_unknown_control() -> None:
    scene = make_scenes(0)[0]

    with pytest.raises(ValueError):
        evaluate_control(scene, 100, "oracle")  # type: ignore[arg-type]  # unknown control fails validation


def test_build_report_rejects_non_positive_seed_count() -> None:
    with pytest.raises(ValueError):
        build_report(seed_count=0)


def test_target_pixels_alone_cannot_detect_an_identical_replacement() -> None:
    scene = Scene("replaced", (_sample(0), replace(_sample(100), available=False)))

    tally = evaluate_control(scene, 100, "target_pixel_compare")

    assert tally.unsafe_dispatches == 1
    assert compare_gap([scene], 100).event_recall == 0
