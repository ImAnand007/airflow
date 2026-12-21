from __future__ import annotations

import pytest

from .mac import skill


@pytest.mark.parametrize(("wins", "failures"), [(0, 2), (1, 2), (10, 2), (19, 2), (40, 3), (100, 4)])
def test_a_skill_that_keeps_failing_is_soon_retired_however_often_it_worked(wins: int, failures: int) -> None:
    broken, failed = skill('press button "New"', wins=wins), 0
    while broken.is_trusted:
        broken, failed = broken.scored(False), failed + 1

    assert failed == failures


def test_one_failure_does_not_retire_a_skill_and_each_win_counts() -> None:
    assert skill('press button "New"', wins=1).scored(False).is_trusted
    assert skill('press button "New"', wins=4, losses=2).scored(True).is_trusted
