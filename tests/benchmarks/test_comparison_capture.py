from dataclasses import asdict
from types import SimpleNamespace

from benchmark import comparison, tasks
from benchmark.comparison_capture import count_no_effect_steps, total_if_complete


class FakeHost:
    def __init__(self, fails_setup: bool = False) -> None:
        self.fails_setup = fails_setup
        self.cleaned = False

    def state(self) -> dict[str, str]:
        if self.fails_setup:
            raise RuntimeError("stage unavailable")

        return {}

    def tidy(self) -> None:
        self.cleaned = True


def _task() -> tasks.Task:
    return tasks.Task("fixture", {"en": "fixture"}, (), (), 5, ("fixture",))


def _timeout(request: str, language: str) -> dict[str, object]:
    raise tasks._Timeout()


def test_setup_failure_is_unscored_and_has_no_agent_measurements() -> None:
    host = FakeHost(fails_setup=True)

    failed = tasks.run_task(_task(), "en", _timeout, host)
    summary, = comparison.summarize_runs([comparison.samples_of({"tasks": [asdict(failed)]})])

    assert host.cleaned and failed.setup_seconds is not None
    assert failed.seconds is None and failed.cost_usd is None
    assert summary.ok_runs == (None,) and not summary.outcome
    assert summary.stage["setup_failed"].maximum == 1
    assert "stage unavailable" in tasks.report([failed])


def test_timeout_has_no_outcome_latency_or_cost() -> None:
    failed = tasks.run_task(_task(), "en", _timeout, FakeHost())

    assert failed.reason == "timeout" and failed.ok is False
    assert failed.seconds is None and failed.cost_usd is None
    assert "cost -" in tasks.report([failed])


def test_agent_zero_and_action_timings_survive_capture() -> None:
    measurements = {"seconds": 0, "ms_first_action": -10, "ms_done": 0, "no_effect_steps": 2}

    completed = tasks.run_task(_task(), "en", lambda request, language: measurements, FakeHost())

    assert completed.seconds == 0 and completed.cost_usd is None
    assert completed.ms_first_action == -10 and completed.ms_done == 0
    assert completed.no_effect_steps == 2 and "| ok | 0.0 |" in tasks.report([completed])


def test_missing_agent_time_is_not_replaced_with_wall_time() -> None:
    completed = tasks.run_task(_task(), "en", lambda request, language: {}, FakeHost())

    assert completed.seconds is None and "| ok | - |" in tasks.report([completed])


def test_incomplete_counts_are_not_totals() -> None:
    assert total_if_complete([0, 0]) == 0
    assert total_if_complete([1, None]) is None
    assert total_if_complete([]) is None


def test_only_reported_no_effect_steps_are_counted() -> None:
    reports = [SimpleNamespace(no_effect_steps=1), SimpleNamespace(no_effect_steps=2)]

    assert count_no_effect_steps(reports) == 3
    assert count_no_effect_steps([]) is None
    assert count_no_effect_steps([*reports, SimpleNamespace()]) is None
