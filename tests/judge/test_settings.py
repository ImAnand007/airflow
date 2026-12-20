from __future__ import annotations

import pytest

from runtime.judge.schema import JudgeError
from runtime.judge.settings import JudgeSettings, current, load
from runtime.judging.core import build


def test_an_absent_block_gives_the_defaults() -> None:
    assert load(None) == JudgeSettings()


def test_the_block_values_are_read_and_typed() -> None:
    block = {"enabled": False, "timeout_ms": 250, "done_timeout_ms": 3000, "done_threshold": 0.6,
             "early_done_threshold": 0.8, "replan_threshold": 0.4, "addressed_threshold": 0.3,
             "model": "fast"}

    assert load(block) == JudgeSettings(
        enabled=False,
        timeout_ms=250.0,
        done_timeout_ms=3000.0,
        done_threshold=0.6,
        early_done_threshold=0.8,
        replan_threshold=0.4,
        addressed_threshold=0.3,
        model="fast",
    )


def test_the_shipped_block_is_valid() -> None:
    shipped = current()

    assert shipped.enabled is True
    assert shipped.timeout_ms == 1500.0
    assert shipped.done_timeout_ms == 4000.0
    assert shipped.addressed_threshold == 0.5
    assert shipped.model == ""


def test_build_takes_the_done_timeout_from_the_settings() -> None:
    judging = build(object(), JudgeSettings(done_timeout_ms=1234.0))

    assert judging is not None
    assert judging.done_timeout_in_seconds == 1.234


@pytest.mark.parametrize("block", [
    "not a mapping",
    [1, 2],
    {"enabled": "yes"},
    {"timeout_ms": 10},
    {"timeout_ms": "fast"},
    {"done_timeout_ms": 10},
    {"done_timeout_ms": "soon"},
    {"done_threshold": 1.5},
    {"early_done_threshold": -0.1},
    {"replan_threshold": "high"},
    {"addressed_threshold": 1.5},
    {"addressed_threshold": -0.1},
    {"model": 5},
])
def test_a_malformed_block_is_refused(block: object) -> None:
    with pytest.raises(JudgeError):
        load(block)
