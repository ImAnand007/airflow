from __future__ import annotations

import pytest

from benchmark.speed.rounds import RoundScenario, measure_rounds, round_scenarios

OWN_BOUND_MS = {"press-then-wait": 3500.0, "keys-that-stay-used": 14500.0}


@pytest.mark.parametrize("scenario", round_scenarios(), ids=lambda scenario: scenario.name)
def test_the_loop_stays_inside_its_share_of_a_round_on_a_page(scenario: RoundScenario) -> None:
    observation = measure_rounds(scenario)
    print(f"\n{observation}")

    assert observation.finished
    assert observation.own_milliseconds <= OWN_BOUND_MS[scenario.name]
