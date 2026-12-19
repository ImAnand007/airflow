from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass

import pytest

from benchmark.long_routing import LatencySummary, main, measure_long_routing, summarize_latencies
from runtime.fast import Step
from runtime.routing import Request, Target


@dataclass(frozen=True)
class _Task:
    language: str
    command: str


class _StepClock:
    def __init__(self, durations_ms: list[float]) -> None:
        self.durations_ms = iter(durations_ms)
        self.now_ns = 0
        self.is_open = False
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        if self.is_open:
            self.now_ns += int(next(self.durations_ms) * 1_000_000)
        self.is_open = not self.is_open

        return self.now_ns


class _FakeRules:
    def __init__(self, steps_by_command: dict[str, list[Step]],
                 task_by_command: dict[str, bool]) -> None:
        self.steps_by_command = steps_by_command
        self.task_by_command = task_by_command
        self.parse_calls: list[tuple[str, str, bool, float, str | None]] = []
        self.is_task_calls: list[tuple[list[Step], str, str]] = []

    def parse(self, text: str, code: str, final: bool = False, quiet_ms: float = 0.0,
              site: str | None = None) -> list[Step]:
        self.parse_calls.append((text, code, final, quiet_ms, site))

        return self.steps_by_command[text]

    def is_task(self, steps: list[Step], text: str, code: str) -> bool:
        self.is_task_calls.append((steps, text, code))

        return self.task_by_command[text]


def _provider(rules_by_language: dict[str, _FakeRules], languages: list[str]) -> Callable[[str], _FakeRules]:
    def router_for_language(language: str) -> _FakeRules:
        languages.append(language)

        return rules_by_language[language]

    return router_for_language


def test_measurement_times_parse_and_task_detection_for_every_task_and_repeat() -> None:
    first = Step(0, "goal", "brain", None, "open the report")
    second = Step(0, "search", "ready", 'open_url "https://example.test"', "search docs")
    tasks = [_Task("en", "open the report"), _Task("es", "search docs")]
    english = _FakeRules({"open the report": [first]}, {"open the report": True})
    spanish = _FakeRules({"search docs": [second]}, {"search docs": False})
    languages: list[str] = []
    clock = _StepClock([10.0, 20.0, 30.0, 40.0])

    report = measure_long_routing(tasks, repeats=2, nanosecond_clock=clock,
                                  router_for_language=_provider({"en": english, "es": spanish}, languages))

    assert languages == ["en", "es"]
    assert clock.calls == 8
    assert english.parse_calls == [("open the report", "en", True, 0.0, None)] * 2
    assert english.is_task_calls == [([first], "open the report", "en")] * 2
    assert spanish.parse_calls == [("search docs", "es", True, 0.0, None)] * 2
    assert spanish.is_task_calls == [([second], "search docs", "es")] * 2
    assert report.tasks == 2 and report.repeats == 2 and report.count == 4
    assert (report.p50_ms, report.p95_ms, report.p99_ms, report.mean_ms) == (25.0, 38.5, 39.7, 25.0)


def test_summary_includes_the_first_measurement_and_its_mean() -> None:
    assert summarize_latencies([10.0, 20.0, 30.0, 40.0]) == LatencySummary(4, 25.0, 38.5, 39.7, 25.0)
    assert summarize_latencies([]) == LatencySummary(0, None, None, None, None)


def test_digest_is_canonical_json_of_steps_and_task_flags_and_repeats_stably() -> None:
    task = _Task("en", "open the report")
    step = Step(0, "goal", "brain", None, "open the report")
    rules = _FakeRules({"open the report": [step]}, {"open the report": True})
    document = [{"steps": [asdict(step)], "is_task": True}]
    expected = hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"),
    ).hexdigest()

    repeated = measure_long_routing([task], repeats=3, nanosecond_clock=_StepClock([1.0, 2.0, 3.0]),
                                    router_for_language=lambda language: rules)
    single = measure_long_routing([task], repeats=1, nanosecond_clock=_StepClock([1.0]),
                                  router_for_language=lambda language: rules)

    assert repeated.digest == single.digest == expected


def test_digest_serializes_control_enums_and_label_sets_deterministically() -> None:
    task = _Task("en", "press ok")
    step = Step(0, "control", "brain", None, "press ok",
                control=Request(Target.NAMED, frozenset({"ok", "cancel"})))
    rules = _FakeRules({"press ok": [step]}, {"press ok": False})

    report = measure_long_routing([task], repeats=2, nanosecond_clock=_StepClock([1.0, 2.0]),
                                  router_for_language=lambda language: rules)

    assert len(report.digest) == 64 and " at 0x" not in report.digest


def test_changing_routing_output_between_repeats_is_rejected() -> None:
    class ChangingRules:
        def __init__(self) -> None:
            self.calls = 0

        def parse(self, text: str, code: str, final: bool = False, quiet_ms: float = 0.0,
                  site: str | None = None) -> list[Step]:
            self.calls += 1

            return [Step(0, "goal", "brain", None, f"run {self.calls}")]

        def is_task(self, steps: list[Step], text: str, code: str) -> bool:
            return True

    rules = ChangingRules()

    with pytest.raises(ValueError, match="changed across repeats"):
        measure_long_routing([_Task("en", "run")], repeats=2, nanosecond_clock=_StepClock([1.0, 2.0]),
                             router_for_language=lambda language: rules)


def test_cli_prints_the_json_summary_for_all_plan_challenges(capsys: pytest.CaptureFixture[str]) -> None:
    status = main(["--repeats", "1"])

    document = json.loads(capsys.readouterr().out)
    assert status == 0
    assert set(document) == {"tasks", "repeats", "count", "p50_ms", "p95_ms", "p99_ms", "mean_ms", "digest"}
    assert (document["tasks"], document["repeats"], document["count"]) == (814, 1, 814)
    assert len(document["digest"]) == 64
    assert all(document[field] >= 0 for field in ("p50_ms", "p95_ms", "p99_ms", "mean_ms"))


@pytest.mark.parametrize("arguments", [["--repeats", "0"], ["--repeats", "-1"]])
def test_cli_rejects_nonpositive_repeats(arguments: list[str]) -> None:
    with pytest.raises(SystemExit, match="2"):
        main(arguments)
