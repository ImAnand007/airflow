from __future__ import annotations

from benchmark.speed.sequence import (
    FOUR_ACTION_COUNT,
    SequenceScenario,
    format_sequence_report,
    measure_sequences,
    sequence_scenarios,
)
from runtime.actions import parse_line


def test_sequence_benchmark_reports_verified_and_unverified_counterparts() -> None:
    observations = measure_sequences()
    print("\n" + format_sequence_report(observations))

    expected = {(scenario.name, verified) for scenario in sequence_scenarios() for verified in (True, False)}
    observed = [(observation.scenario, observation.verified) for observation in observations]
    assert len(observed) == len(set(observed))
    assert set(observed) == expected
    for observation in observations:
        assert observation.finished, observation.scenario
        assert observation.successful_actions == FOUR_ACTION_COUNT, observation.scenario
        assert observation.window_tree_reads > 0, observation.scenario
        assert observation.settle_wait_in_milliseconds >= 0.0, observation.scenario
        if observation.verified:
            assert observation.window_tree_reads == FOUR_ACTION_COUNT, observation.scenario
            assert observation.settle_wait_in_milliseconds == 0.0, observation.scenario
        else:
            transitions = FOUR_ACTION_COUNT - 1
            assert observation.window_tree_reads <= 1 + 2 * transitions, observation.scenario


def test_a_sequence_scenario_has_an_earlier_next_action_naming_a_target() -> None:
    target_lists = [_targets(scenario) for scenario in sequence_scenarios()]

    assert all(len(targets) == FOUR_ACTION_COUNT for targets in target_lists)
    assert any(targets[1] is not None for targets in target_lists)


def _targets(scenario: SequenceScenario) -> tuple[int | None, ...]:
    parsed = [parse_line(line) for line in scenario.actions]
    if any(action is None for action in parsed):
        raise AssertionError(f"scenario line did not parse: {scenario.name}")
    return tuple(action.target for action in parsed if action is not None)
