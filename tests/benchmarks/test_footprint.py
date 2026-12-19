from __future__ import annotations

import json

import pytest

from benchmark import footprint, residency
from benchmark.residency import Budget, GIB, MIB, Request
from runtime import capacity


class FakeTimer:
    def __init__(self) -> None:
        self._now = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self._now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self._now += seconds


class FakeSampler:
    def __init__(self, readings: list[object]) -> None:
        self._readings = readings
        self.calls = 0

    def read_rss_in_bytes(self, pid: int) -> object:
        value = self._readings[min(self.calls, len(self._readings) - 1)]
        self.calls += 1
        return value


def test_a_run_reports_the_startup_peak_and_end_in_mib() -> None:
    sampler = FakeSampler([100 * MIB, 300 * MIB, 200 * MIB, 250 * MIB])
    request = Request(42, Budget(0.5, 4))

    samples = residency.collect(sampler, FakeTimer(), request)
    measured = residency.summarize(samples)

    assert measured.samples == 4
    assert measured.startup_in_mib == 100.0
    assert measured.peak_in_mib == 300.0
    assert measured.end_in_mib == 250.0
    assert measured.is_complete


def test_sampling_stops_when_the_process_is_gone() -> None:
    sampler = FakeSampler([100 * MIB, None])
    request = Request(1, Budget(0.5, 5))

    samples = residency.collect(sampler, FakeTimer(), request)
    measured = residency.summarize(samples)

    assert sampler.calls == 2
    assert measured.samples == 2
    assert measured.end_in_mib == 100.0
    assert not measured.is_complete


@pytest.mark.parametrize("reading", ["not a number", -1, 0, True, 1.5, None])
def test_a_reading_that_is_not_a_positive_number_is_missing(reading: object) -> None:
    request = Request(1, Budget(0.5, 3))

    samples = residency.collect(FakeSampler([reading]), FakeTimer(), request)
    measured = residency.summarize(samples)

    assert len(samples) == 1
    assert measured.startup_in_mib is None and measured.peak_in_mib is None and measured.end_in_mib is None
    assert not measured.is_complete


@pytest.mark.parametrize("text, expected", [(" 1024\n", MIB), ("2048", 2 * MIB), ("", None), ("abc", None),
                                            ("-3", None)])
def test_ps_output_is_read_only_as_a_positive_number(text: str, expected: int | None) -> None:
    assert residency.parse_ps_output(text) == expected


@pytest.mark.parametrize("interval, samples", [(0.01, 10), (61.0, 10), ("half", 10), (0.5, 0), (0.5, 4000),
                                               (0.5, 1.5), (True, 10)])
def test_a_budget_out_of_range_is_refused(interval: object, samples: object) -> None:
    with pytest.raises(ValueError):
        residency.parse_budget(interval, samples)


def test_a_budget_at_its_bounds_is_kept() -> None:
    assert residency.parse_budget(0.05, 1) == Budget(0.05, 1)
    assert residency.parse_budget(60.0, 3600) == Budget(60.0, 3600)


@pytest.mark.parametrize("gib, tier", [(8, residency.TIER_SMALL), (16, residency.TIER_MEDIUM),
                                       (24, residency.TIER_LARGE)])
def test_the_capacity_tier_follows_the_physical_memory(gib: int, tier: str) -> None:
    assert residency.tier_of(capacity.settings(lambda: gib * GIB)) == tier


def test_the_summary_reports_numbers_and_the_capacity_tier() -> None:
    machine = footprint.Machine(FakeSampler([200 * MIB, 400 * MIB]), FakeTimer(), lambda: 16 * GIB)

    summary = footprint.run_sampling(machine, Request(7, Budget(0.5, 2)))

    assert summary["pid"] == 7
    assert summary["samples"] == 2 and summary["readable_samples"] == 2
    assert summary["startup_in_mib"] == 200.0
    assert summary["peak_in_mib"] == 400.0 and summary["end_in_mib"] == 400.0
    assert summary["physical_gib"] == 16.0
    assert summary["capacity_tier"] == residency.TIER_MEDIUM


def test_an_unreadable_physical_memory_uses_the_small_tier() -> None:
    machine = footprint.Machine(FakeSampler([100 * MIB]), FakeTimer(), lambda: None)

    summary = footprint.run_sampling(machine, Request(1, Budget(0.5, 1)))

    assert summary["physical_gib"] is None
    assert summary["capacity_tier"] == residency.TIER_SMALL


def test_comparing_an_eight_and_a_sixteen_gib_recording_reports_the_difference() -> None:
    first = residency.Recording(8.0, residency.TIER_SMALL, 100.0, 300.0, 200.0)
    second = residency.Recording(16.0, residency.TIER_MEDIUM, 200.0, 700.0, 500.0)

    compared = residency.compare_recordings(first, second)

    assert compared["first_physical_gib"] == 8.0 and compared["second_physical_gib"] == 16.0
    assert compared["peak_in_mib_difference"] == 400.0
    assert compared["end_in_mib_difference"] == 300.0


def test_a_comparison_with_a_missing_value_does_not_invent_a_difference() -> None:
    first = residency.Recording(8.0, residency.TIER_SMALL, None, None, None)
    second = residency.Recording(16.0, residency.TIER_MEDIUM, 200.0, 700.0, 500.0)

    compared = residency.compare_recordings(first, second)

    assert compared["peak_in_mib_difference"] is None
    assert compared["end_in_mib_difference"] is None


def test_a_saved_summary_is_read_into_a_recording() -> None:
    recording = residency.recording_from_summary({"physical_gib": 16.0, "capacity_tier": "medium",
                                                 "startup_in_mib": 1.0, "peak_in_mib": 2.0, "end_in_mib": 3.0})

    assert recording == residency.Recording(16.0, "medium", 1.0, 2.0, 3.0)


@pytest.mark.parametrize("summary", ["nope", {"physical_gib": "8"}, {"capacity_tier": 3}, {"peak_in_mib": True}])
def test_a_malformed_recording_is_refused(summary: object) -> None:
    with pytest.raises(ValueError):
        residency.recording_from_summary(summary)


def test_the_comparison_command_reads_two_saved_summaries(tmp_path, capsys) -> None:
    first, second = tmp_path / "eight.json", tmp_path / "sixteen.json"
    first.write_text(json.dumps({"physical_gib": 8.0, "capacity_tier": "small",
                                 "peak_in_mib": 300.0, "end_in_mib": 200.0}), encoding="utf-8")
    second.write_text(json.dumps({"physical_gib": 16.0, "capacity_tier": "medium",
                                  "peak_in_mib": 700.0, "end_in_mib": 500.0}), encoding="utf-8")

    assert footprint.main(["--compare", str(first), str(second)]) == 0

    assert json.loads(capsys.readouterr().out)["peak_in_mib_difference"] == 400.0


def test_sampling_without_a_pid_is_refused() -> None:
    with pytest.raises(SystemExit):
        footprint.main([])


def test_an_out_of_range_interval_is_refused_before_any_sampling() -> None:
    with pytest.raises(SystemExit):
        footprint.main(["--pid", "1", "--interval", "0"])
