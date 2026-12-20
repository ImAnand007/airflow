from __future__ import annotations

from collections.abc import Callable

from runtime.frames.policy import (
    DEFAULT_CHANGE_THRESHOLD,
    DEFAULT_HEARTBEAT_IN_SECONDS,
    DEFAULT_JPEG_QUALITY,
    DEFAULT_LONGEST_EDGE_IN_PIXELS,
    policy_for,
)


def loader(configuration: dict) -> Callable[[], dict]:
    return lambda: configuration


def test_the_policy_comes_from_the_frames_block() -> None:
    configuration = {"frames": {"longest_edge": 512, "jpeg_quality": 60, "change_threshold": 3.0,
                                "heartbeat_s": 1.5}}

    policy = policy_for(loader=loader(configuration))

    assert policy.longest_edge_in_pixels == 512
    assert policy.jpeg_quality == 60
    assert policy.change_threshold == 3.0
    assert policy.heartbeat_in_seconds == 1.5


def test_a_missing_frames_block_takes_the_shipped_defaults() -> None:
    policy = policy_for(loader=loader({}))

    assert policy.longest_edge_in_pixels == DEFAULT_LONGEST_EDGE_IN_PIXELS
    assert policy.jpeg_quality == DEFAULT_JPEG_QUALITY
    assert policy.change_threshold == DEFAULT_CHANGE_THRESHOLD
    assert policy.heartbeat_in_seconds == DEFAULT_HEARTBEAT_IN_SECONDS


def test_a_model_prefix_takes_its_own_longest_edge() -> None:
    configuration = {"frames": {"longest_edge": 1024, "model_longest_edge": {"gemini": 1568}}}

    policy = policy_for("gemini-3.1-flash-lite", loader=loader(configuration))

    assert policy.longest_edge_in_pixels == 1568


def test_the_first_matching_model_prefix_wins() -> None:
    configuration = {"frames": {"model_longest_edge": {"deepseek/deepseek-v4.1": 2048,
                                                       "deepseek/": 1024}}}

    policy = policy_for("deepseek/deepseek-v4.1-flash", loader=loader(configuration))

    assert policy.longest_edge_in_pixels == 2048


def test_an_unknown_model_takes_the_default_longest_edge() -> None:
    configuration = {"frames": {"longest_edge": 1024, "model_longest_edge": {"gemini": 1568}}}

    policy = policy_for("openai/o3", loader=loader(configuration))

    assert policy.longest_edge_in_pixels == 1024


def test_a_model_without_an_id_takes_the_default_longest_edge() -> None:
    configuration = {"frames": {"longest_edge": 1024, "model_longest_edge": {"gemini": 1568}}}

    policy = policy_for(loader=loader(configuration))

    assert policy.longest_edge_in_pixels == 1024


def test_an_edge_that_is_not_a_positive_integer_falls_back() -> None:
    configuration = {"frames": {"longest_edge": -5, "jpeg_quality": "crisp", "change_threshold": -1.0,
                                "heartbeat_s": "soon"}}

    policy = policy_for(loader=loader(configuration))

    assert policy.longest_edge_in_pixels == DEFAULT_LONGEST_EDGE_IN_PIXELS
    assert policy.jpeg_quality == DEFAULT_JPEG_QUALITY
    assert policy.change_threshold == DEFAULT_CHANGE_THRESHOLD
    assert policy.heartbeat_in_seconds == DEFAULT_HEARTBEAT_IN_SECONDS


def test_a_jpeg_quality_out_of_range_is_clamped() -> None:
    highest = policy_for(loader=loader({"frames": {"jpeg_quality": 400}}))
    lowest = policy_for(loader=loader({"frames": {"jpeg_quality": -3}}))

    assert highest.jpeg_quality == 95
    assert lowest.jpeg_quality == 1


def test_the_shipped_configuration_has_a_frames_block() -> None:
    policy = policy_for()

    assert policy.longest_edge_in_pixels >= 1
    assert 0 < policy.jpeg_quality <= 95
    assert policy.heartbeat_in_seconds > 0
