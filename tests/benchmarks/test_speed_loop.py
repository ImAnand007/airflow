from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedReader
from benchmark.speed.run import OVERHEAD_BOUND_MS, measure
from benchmark.speed.scenarios import NOTES, WINDOW_LABELS, all_scenarios
from runtime import axtree

FAST = {"first_line_ms": 5.0, "line_gap_ms": 1.0, "app_delay_ms": 1.0}


def test_the_simulated_app_shows_its_change_only_after_it_reacts():
    clock = SimulatedClock()
    app = SimulatedApp(NOTES)
    reader = SimulatedReader(app, clock)

    before = [element.label for element in axtree.capture(reader).elements]
    app.react()
    after = [element.label for element in axtree.capture(reader).elements]

    assert list(WINDOW_LABELS) == [label for label in before if label in WINDOW_LABELS]
    assert NOTES.reacts_with in after and NOTES.reacts_with not in before


def test_every_speed_scenario_finishes_within_the_overhead_bound():
    for scenario in all_scenarios():
        timing = measure(scenario, runs=1, seed=1, **FAST)[0]

        assert timing.success, scenario.name
        assert timing.actions >= scenario.expected_actions, scenario.name
        assert timing.first_action_overhead_ms < OVERHEAD_BOUND_MS, scenario.name
        assert timing.done_overhead_ms < OVERHEAD_BOUND_MS, scenario.name


def test_the_simulated_model_and_app_time_leave_the_reported_overhead():
    scenario = all_scenarios()[0]

    timing = measure(scenario, runs=1, seed=1, first_line_ms=200.0, line_gap_ms=40.0, app_delay_ms=20.0)[0]

    assert timing.model_ms >= 200.0
    assert timing.app_ms == 20.0
    assert timing.done_overhead_ms < timing.done_ms
    assert timing.first_action_overhead_ms < timing.first_action_ms


def test_the_simulated_timings_repeat_for_one_seed():
    scenario = all_scenarios()[0]

    first = measure(scenario, runs=3, seed=7, **FAST)
    again = measure(scenario, runs=3, seed=7, **FAST)

    assert [(t.model_ms, t.app_ms, t.planner_calls) for t in first] == \
        [(t.model_ms, t.app_ms, t.planner_calls) for t in again]
