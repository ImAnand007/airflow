import json

import pytest

from benchmark.challenges.quick import Request, requests
from benchmark.routing_latency import (
    LatencySummary, main, measure_latency, partial_prefixes, summarize_latencies,
)


class _StepClock:
    def __init__(self, durations_ms: list[float]) -> None:
        self.durations_ms = iter(durations_ms)
        self.now_ns = 0
        self.is_open = False

    def __call__(self) -> int:
        if self.is_open:
            self.now_ns += int(next(self.durations_ms) * 1_000_000)
        self.is_open = not self.is_open

        return self.now_ns


def _finder_requests() -> list[Request]:
    return [task for task in requests() if task.lang == "en" and task.id == "desk-openapp-finder-1"]


def test_incremental_prefixes_grow_one_word_at_a_time_before_the_complete_command() -> None:
    assert partial_prefixes("open the downloads folder") == ("open", "open the", "open the downloads")
    assert partial_prefixes("open") == ()


def test_summary_keeps_the_first_call_out_of_the_percentiles() -> None:
    summary = summarize_latencies([500.0, 10.0, 20.0, 30.0, 40.0, 50.0])

    assert summary == LatencySummary(500.0, 5, 30.0, 48.0, 49.6)


def test_summary_without_calls_has_no_percentiles() -> None:
    assert summarize_latencies([]) == LatencySummary(None, 0, None, None, None)


def test_measurement_separates_the_first_partial_and_complete_calls() -> None:
    clock = _StepClock([100.0, 80.0, 2.0, 3.0])

    report = measure_latency(_finder_requests(), repeats=2, nanosecond_clock=clock)

    assert (report.tasks, report.repeats) == (1, 2)
    assert report.partial == LatencySummary(100.0, 1, 2.0, 2.0, 2.0)
    assert report.complete == LatencySummary(80.0, 1, 3.0, 3.0, 3.0)


def test_cli_prints_the_json_summary_for_the_selected_quick_task(capsys: pytest.CaptureFixture[str]) -> None:
    status = main(["--language", "en", "--id", "desk-math-addition-1", "--repeats", "2"])

    document = json.loads(capsys.readouterr().out)
    assert status == 0
    assert set(document) == {"tasks", "repeats", "complete", "partial"}
    assert (document["tasks"], document["repeats"]) == (1, 2)
    assert document["complete"]["count"] == 1 and document["complete"]["first_ms"] is not None
    assert document["partial"]["count"] == 7 and document["partial"]["first_ms"] is not None
    assert set(document["partial"]) == {"first_ms", "count", "p50_ms", "p95_ms", "p99_ms"}


@pytest.mark.parametrize("arguments", [
    ["--id", "nothing"],
    ["--repeats", "0"],
])
def test_cli_rejects_an_unknown_task_or_nonpositive_repeats(arguments: list[str]) -> None:
    with pytest.raises(SystemExit, match="2"):
        main(arguments)
