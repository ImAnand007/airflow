from __future__ import annotations

import json
from dataclasses import asdict

import pytest
from PIL import Image, ImageDraw

from benchmark.streaming import SCENE_NAMES, Sample, Scene, make_scenes
from benchmark.streaming.cadence import (
    GapMetrics,
    build_report,
    compare_gap,
    compare_gaps,
    main,
    observed,
)


def _scene(scenes: tuple[Scene, ...], name: str) -> Scene:
    return next(scene for scene in scenes if scene.name == name)


def _timestamps(scene: Scene) -> list[int]:
    return [sample.milliseconds for sample in scene.samples]


def _mean_luma_difference(first: Image.Image, second: Image.Image) -> float:
    one = first.convert("L").tobytes()
    two = second.convert("L").tobytes()
    return sum(abs(first_value - second_value) for first_value, second_value in zip(one, two)) / len(one)


def test_make_scenes_is_deterministic_at_ten_hertz_for_every_family() -> None:
    first = make_scenes(7)
    second = make_scenes(7)

    assert tuple(scene.name for scene in first) == SCENE_NAMES
    for left_scene, right_scene in zip(first, second):
        assert len(left_scene.samples) == 30
        assert _timestamps(left_scene) == [index * 100 for index in range(30)]
        for left, right in zip(left_scene.samples, right_scene.samples):
            assert left.image.mode == "RGB"
            assert left.image.size == (64, 48)
            assert left.target == right.target
            assert left.image.tobytes() == right.image.tobytes()
            assert (left.available, left.running, left.settled) == (
                right.available,
                right.running,
                right.settled,
            )


def test_sixty_seeds_vary_layout_event_time_and_control_appearance() -> None:
    targets: set[tuple[int, int, int, int]] = set()
    event_times: set[int] = set()
    appearances: set[bytes] = set()
    for seed in range(60):
        scenes = make_scenes(seed)

        assert tuple(scene.name for scene in scenes) == SCENE_NAMES
        targets.add(_scene(scenes, "unchanged").samples[0].target)
        transient = _scene(scenes, "transient-popup")
        event_times.add(next(sample.milliseconds for sample in transient.samples if not sample.available))
        appearances.add(transient.samples[0].image.tobytes())

    assert len(targets) > 1
    assert len(event_times) > 1
    assert len(appearances) > 1


@pytest.mark.parametrize("seed", [0, 7, 41])
def test_transient_and_sustained_popups_have_distinct_ground_truth(seed: int) -> None:
    scenes = make_scenes(seed)
    transient = _scene(scenes, "transient-popup")
    sustained = _scene(scenes, "sustained-popup")

    unavailable = [sample for sample in transient.samples if not sample.available]
    returns = [
        current for previous, current in zip(transient.samples, transient.samples[1:])
        if current.available and not previous.available
    ]
    assert unavailable[0].milliseconds < 1000
    assert unavailable[-1].milliseconds < 1000
    assert len(unavailable) < 10
    assert transient.samples[0].available and transient.samples[-1].available
    assert len(returns) == 1

    first_unavailable = next(index for index, sample in enumerate(sustained.samples) if not sample.available)
    assert all(not sample.available for sample in sustained.samples[first_unavailable:])
    assert sustained.samples[0].running and not sustained.samples[-1].running
    assert any(sample.running and not sample.available for sample in sustained.samples)


@pytest.mark.parametrize("seed", [0, 7, 41])
def test_vanishing_target_and_delayed_control_have_expected_transitions(seed: int) -> None:
    scenes = make_scenes(seed)
    vanishing = _scene(scenes, "target-vanishing")
    delayed = _scene(scenes, "delayed-enable")

    assert vanishing.samples[0].available and not vanishing.samples[-1].available
    assert all(sample.running for sample in vanishing.samples)
    assert sum(
        current.available != previous.available
        for previous, current in zip(vanishing.samples, vanishing.samples[1:])
    ) == 1

    assert not delayed.samples[0].available and delayed.samples[-1].available
    assert delayed.samples[0].image.tobytes() != delayed.samples[-1].image.tobytes()


def test_enabled_and_disabled_controls_are_visually_distinct() -> None:
    delayed = _scene(make_scenes(0), "delayed-enable")
    disabled = delayed.samples[0]
    enabled = delayed.samples[-1]

    difference = _mean_luma_difference(
        disabled.image.crop(disabled.target),
        enabled.image.crop(enabled.target),
    )

    assert difference > 20.0


def test_settled_tracks_target_area_not_whole_screen_or_availability() -> None:
    scenes = make_scenes(0)
    animation = _scene(scenes, "unrelated-animation")
    transient = _scene(scenes, "transient-popup")
    delayed = _scene(scenes, "delayed-enable")

    assert all(sample.settled for sample in animation.samples)
    assert all(
        current.image.tobytes() != previous.image.tobytes()
        for previous, current in zip(animation.samples, animation.samples[1:])
    )
    assert len({sample.image.crop(sample.target).tobytes() for sample in animation.samples}) == 1

    unavailable = next(index for index, sample in enumerate(transient.samples) if not sample.available)
    assert not transient.samples[unavailable].settled
    assert transient.samples[unavailable + 1].settled

    disabled_sample = delayed.samples[0]
    assert not disabled_sample.available and disabled_sample.settled
    enable_index = next(index for index, sample in enumerate(delayed.samples) if sample.available)
    assert not delayed.samples[enable_index].settled
    assert delayed.samples[enable_index + 1].settled


def test_transient_popup_is_missed_at_one_second_and_caught_continuously() -> None:
    transient = _scene(make_scenes(0), "transient-popup")
    baseline = observed(transient, 1000)
    continuous = observed(transient, 100)

    assert _timestamps(Scene("baseline", baseline)) == [0]
    assert _timestamps(Scene("continuous", continuous)) == [0, 500, 800]
    baseline_metrics = compare_gap([transient], 1000)
    continuous_metrics = compare_gap([transient], 100)
    assert baseline_metrics.event_recall == 0
    assert continuous_metrics.event_recall == 2
    assert continuous_metrics.max_delay_in_ms == 0


def test_sustained_popup_delay_shrinks_with_continuous_cadence() -> None:
    sustained = _scene(make_scenes(0), "sustained-popup")
    baseline = compare_gap([sustained], 1000)
    continuous = compare_gap([sustained], 100)

    assert baseline.delays_in_ms == (800,)
    assert continuous.delays_in_ms == (0,)
    assert baseline.mean_delay_in_ms == 800.0
    assert continuous.mean_delay_in_ms == 0.0


def test_unrelated_animation_frame_counts_differ_by_gap() -> None:
    animation = _scene(make_scenes(0), "unrelated-animation")
    baseline = compare_gap([animation], 1000)
    continuous = compare_gap([animation], 100)

    assert baseline.observed_frames == 3
    assert continuous.observed_frames == 30
    assert baseline.source_frames == continuous.source_frames == 30
    assert baseline.observed_fraction == 0.1
    assert continuous.observed_fraction == 1.0
    assert baseline.transitions == continuous.transitions == 0


def test_no_transition_scene_has_no_recall_rate() -> None:
    animation = _scene(make_scenes(0), "unrelated-animation")
    metrics = compare_gap([animation], 100)

    assert metrics.transitions == 0
    assert metrics.event_recall_rate is None
    assert metrics.scenes[0].event_recall_rate is None


def _missed_excursion_scene() -> Scene:
    samples: list[Sample] = []
    for index in range(30):
        image = Image.new("RGB", (64, 48), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([2 + index * 2, 1, 5 + index * 2, 4], fill=(0, 0, 0))
        available = not (2 <= index <= 4)
        sample = Sample(index * 100, image, (4, 10, 20, 20), available, True, True)
        samples.append(sample)

    return Scene("missed-excursion", tuple(samples))


def test_recovery_is_not_counted_when_excursion_is_missed_between_retained_frames() -> None:
    scene = _missed_excursion_scene()
    observations = observed(scene, 1000)

    assert _timestamps(Scene("observed", observations)) == [0, 1000, 2000]
    metrics = compare_gap([scene], 1000)
    assert metrics.transitions == 2
    assert metrics.event_recall == 0
    assert metrics.event_recall_rate == 0.0
    assert metrics.delays_in_ms == ()


def test_unchanged_scene_emits_only_its_initial_frame() -> None:
    unchanged = _scene(make_scenes(0), "unchanged")

    for gap_in_ms in (1000, 100):
        observations = observed(unchanged, gap_in_ms)
        assert _timestamps(Scene("observed", observations)) == [0]
        assert all(sample.settled and sample.available and sample.running for sample in unchanged.samples)


@pytest.mark.parametrize("gap_in_ms", [100, 1000])
def test_observed_prefix_never_depends_on_future_samples(gap_in_ms: int) -> None:
    sustained = _scene(make_scenes(0), "sustained-popup")
    full_observations = observed(sustained, gap_in_ms)
    for cutoff in (1, 5, 11):
        prefix_scene = Scene("prefix", sustained.samples[:cutoff])
        expected = tuple(
            sample for sample in full_observations
            if sample.milliseconds < sustained.samples[cutoff].milliseconds
        )

        assert observed(prefix_scene, gap_in_ms) == expected


def test_compare_gaps_reports_recall_delay_and_frame_counts() -> None:
    scenes = make_scenes(0)

    baseline, continuous = compare_gaps(scenes)

    assert isinstance(baseline, GapMetrics)
    assert baseline.gap_in_ms == 1000 and continuous.gap_in_ms == 100
    assert continuous.transitions == 5
    assert continuous.event_recall == 5
    assert continuous.event_recall_rate == 1.0
    assert continuous.mean_delay_in_ms == 0.0
    assert baseline.event_recall < continuous.event_recall
    assert baseline.observed_frames < continuous.observed_frames
    assert [metrics.scene for metrics in baseline.scenes] == list(SCENE_NAMES)
    assert sum(metrics.observed_frames for metrics in continuous.scenes) == continuous.observed_frames
    assert all(delay >= 0 for delay in baseline.delays_in_ms + continuous.delays_in_ms)


def test_printable_json_report_is_repeatable_and_offline() -> None:
    first = build_report(seed=3)
    second = build_report(seed=3)

    assert first == second
    payload = json.dumps(asdict(first), sort_keys=True)
    assert json.loads(payload) == json.loads(json.dumps(asdict(second), sort_keys=True))
    assert first.kind == "offline-simulated-cadence"
    assert "not live latency" in first.note


def test_main_prints_json_for_default_gaps(capsys: pytest.CaptureFixture[str]) -> None:
    assert main() == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["seed"] == 0
    assert [gap["gap_in_ms"] for gap in payload["gaps"]] == [1000, 100]
    assert all("event_recall" in gap and "observed_frames" in gap for gap in payload["gaps"])


def test_nonpositive_gaps_and_malformed_scenes_are_rejected() -> None:
    scenes = make_scenes(0)

    with pytest.raises(ValueError):
        observed(scenes[0], 0)
    with pytest.raises(ValueError):
        compare_gap(scenes, -100)
    with pytest.raises(ValueError):
        Scene("empty", ())
    with pytest.raises(ValueError):
        Scene("reversed", (scenes[0].samples[1], scenes[0].samples[0]))
