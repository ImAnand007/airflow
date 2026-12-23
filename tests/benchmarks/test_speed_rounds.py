from __future__ import annotations

from pathlib import Path

import pytest

from benchmark.speed.rounds import RoundScenario, measure_rounds, round_scenarios

MOST_TREE_READS = {"press-then-wait": 13, "keys-that-stay-used": 21, "press-while-the-reply-goes-on": 10,
                   "press-on-a-page-that-never-rests": 13}
OWN_BOUND_MS = {"press-then-wait": 2800.0, "keys-that-stay-used": 6500.0, "press-while-the-reply-goes-on": 1700.0,
                "press-on-a-page-that-never-rests": 2100.0}


@pytest.mark.parametrize("scenario", round_scenarios(), ids=lambda scenario: scenario.name)
def test_the_loop_stays_inside_its_share_of_a_round_on_a_page(scenario: RoundScenario) -> None:
    observation = measure_rounds(scenario)
    print(f"\n{observation}")

    assert observation.finished
    assert observation.window_tree_reads <= MOST_TREE_READS[scenario.name]
    assert observation.own_milliseconds <= OWN_BOUND_MS[scenario.name]


def test_a_made_up_task_teaches_nothing_to_this_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    learned = tmp_path / "world.yaml"
    monkeypatch.setenv("AIRFLOW_WORLD", "1")
    monkeypatch.setenv("AIRFLOW_WORLD_FILE", str(learned))
    for scenario in round_scenarios():
        measure_rounds(scenario)

    assert not learned.exists()
