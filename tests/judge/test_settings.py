from __future__ import annotations

import pytest

from runtime.judge.schema import JudgeError
from runtime.judge.settings import JudgeSettings, current, load


def test_an_absent_block_gives_the_defaults() -> None:
    assert load(None) == JudgeSettings()


def test_the_block_values_are_read_and_typed() -> None:
    block = {"enabled": False, "timeout_ms": 250, "done_threshold": 0.6,
             "early_done_threshold": 0.8, "replan_threshold": 0.4, "model": "fast"}

    assert load(block) == JudgeSettings(False, 250.0, 0.6, 0.8, 0.4, "fast")


def test_the_shipped_block_is_valid() -> None:
    shipped = current()

    assert shipped.enabled is True
    assert shipped.timeout_ms == 1500.0
    assert shipped.model == ""


@pytest.mark.parametrize("block", [
    "not a mapping",
    [1, 2],
    {"enabled": "yes"},
    {"timeout_ms": 10},
    {"timeout_ms": "fast"},
    {"done_threshold": 1.5},
    {"early_done_threshold": -0.1},
    {"replan_threshold": "high"},
    {"model": 5},
])
def test_a_malformed_block_is_refused(block: object) -> None:
    with pytest.raises(JudgeError):
        load(block)
