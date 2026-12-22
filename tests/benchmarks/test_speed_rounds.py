from __future__ import annotations

from pathlib import Path

import pytest

from benchmark.speed.rounds import RoundScenario, measure_rounds, round_scenarios

OWN_BOUND_MS = {"press-then-wait": 2800.0, "keys-that-stay-used": 6500.0}


@pytest.mark.parametrize("scenario", round_scenarios(), ids=lambda scenario: scenario.name)
def test_the_loop_stays_inside_its_share_of_a_round_on_a_page(scenario: RoundScenario) -> None:
    observation = measure_rounds(scenario)
    print(f"\n{observation}")

    assert observation.finished
    assert observation.own_milliseconds <= OWN_BOUND_MS[scenario.name]


def test_a_made_up_task_teaches_nothing_to_this_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    learned = tmp_path / "world.yaml"
    monkeypatch.setenv("AIRFLOW_WORLD", "1")
    monkeypatch.setenv("AIRFLOW_WORLD_FILE", str(learned))
    for scenario in round_scenarios():
        measure_rounds(scenario)

    assert not learned.exists()
