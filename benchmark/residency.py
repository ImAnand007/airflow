from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from runtime import capacity

MIB = 1024 ** 2
GIB = 1024 ** 3
KIB = 1024

DEFAULT_INTERVAL_IN_SECONDS = 0.5
MINIMUM_INTERVAL_IN_SECONDS = 0.05
MAXIMUM_INTERVAL_IN_SECONDS = 60.0
DEFAULT_SAMPLES = 240
MINIMUM_SAMPLES = 1
MAXIMUM_SAMPLES = 3600

TIER_SMALL = "small"
TIER_MEDIUM = "medium"
TIER_LARGE = "large"

RSS_COLUMN = "rss="


@dataclass(frozen=True)
class MemorySample:
    elapsed_in_seconds: float
    rss_in_bytes: int | None


@dataclass(frozen=True)
class Budget:
    interval_in_seconds: float
    samples: int


@dataclass(frozen=True)
class Request:
    pid: int
    budget: Budget


@dataclass(frozen=True)
class Footprint:
    samples: int
    readable_samples: int
    elapsed_in_seconds: float
    startup_in_mib: float | None
    peak_in_mib: float | None
    end_in_mib: float | None

    @property
    def is_complete(self) -> bool:
        """Whether every sample was read: a shorter run means the process went away."""
        return self.readable_samples == self.samples


@dataclass(frozen=True)
class Recording:
    physical_gib: float | None
    capacity_tier: str | None
    startup_in_mib: float | None
    peak_in_mib: float | None
    end_in_mib: float | None


class Sampler(Protocol):
    def read_rss_in_bytes(self, pid: int) -> int | None:
        """The resident size of the process in bytes, or None when it is gone or unreadable."""


class Timer(Protocol):
    def now(self) -> float:
        """Seconds from an arbitrary monotonic origin."""

    def sleep(self, seconds: float) -> None:
        """Wait for the given number of seconds."""


def parse_budget(interval_in_seconds: object, samples: object) -> Budget:
    """Bound the sampling interval and the number of samples, refusing what is out of range.

    Raises:
        ValueError: the interval or the sample count falls outside its allowed range.
    """
    return Budget(_valid_interval(interval_in_seconds), _valid_samples(samples))


def collect(sampler: Sampler, timer: Timer, request: Request) -> list[MemorySample]:
    """Sample the process until the budget is spent or a reading comes back unreadable."""
    started_at = timer.now()
    samples: list[MemorySample] = []
    for index in range(request.budget.samples):
        rss_in_bytes = _valid_rss_in_bytes(sampler.read_rss_in_bytes(request.pid))
        samples.append(MemorySample(timer.now() - started_at, rss_in_bytes))
        if rss_in_bytes is None or index + 1 == request.budget.samples:
            break
        timer.sleep(request.budget.interval_in_seconds)
    return samples


def summarize(samples: list[MemorySample]) -> Footprint:
    """The startup, peak and end resident size of the readings that were valid."""
    readings = [sample.rss_in_bytes for sample in samples if sample.rss_in_bytes is not None]
    elapsed = samples[-1].elapsed_in_seconds if samples else 0.0

    if not readings:
        return Footprint(len(samples), 0, elapsed, None, None, None)

    return Footprint(len(samples), len(readings), elapsed,
                     _to_mib(readings[0]), _to_mib(max(readings)), _to_mib(readings[-1]))


def parse_ps_output(text: str) -> int | None:
    """The resident size `ps -o rss=` printed for one process, in bytes, or None."""
    stripped = text.strip()
    if not stripped.isascii() or not stripped.isdigit():
        return None
    return int(stripped) * KIB


def tier_of(settings: capacity.Settings) -> str:
    """The named capacity tier of a decision from `runtime.capacity`."""
    if not settings.pointer:
        return TIER_SMALL
    return TIER_LARGE if settings.whole_sentence_models else TIER_MEDIUM


def compare_recordings(first: Recording, second: Recording) -> dict[str, object]:
    """The peak and end differences between two recordings, second minus first, in MiB."""
    return {
        "first_physical_gib": first.physical_gib,
        "second_physical_gib": second.physical_gib,
        "first_capacity_tier": first.capacity_tier,
        "second_capacity_tier": second.capacity_tier,
        "peak_in_mib_difference": _difference(first.peak_in_mib, second.peak_in_mib),
        "end_in_mib_difference": _difference(first.end_in_mib, second.end_in_mib),
    }


def recording_from_summary(summary: object) -> Recording:
    """Read a saved footprint summary, refusing a value the comparison cannot use.

    Raises:
        ValueError: the summary is not a mapping or a field does not have the expected type.
    """
    if not isinstance(summary, dict):
        raise ValueError("the recording must be a JSON object")

    return Recording(
        physical_gib=_optional_number(summary.get("physical_gib"), "physical_gib"),
        capacity_tier=_optional_text(summary.get("capacity_tier"), "capacity_tier"),
        startup_in_mib=_optional_number(summary.get("startup_in_mib"), "startup_in_mib"),
        peak_in_mib=_optional_number(summary.get("peak_in_mib"), "peak_in_mib"),
        end_in_mib=_optional_number(summary.get("end_in_mib"), "end_in_mib"),
    )


def _valid_rss_in_bytes(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _valid_interval(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("interval_in_seconds must be a number")
    if not MINIMUM_INTERVAL_IN_SECONDS <= value <= MAXIMUM_INTERVAL_IN_SECONDS:
        raise ValueError(
            f"interval_in_seconds must be between {MINIMUM_INTERVAL_IN_SECONDS} and {MAXIMUM_INTERVAL_IN_SECONDS}")
    return float(value)


def _valid_samples(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("samples must be a whole number")
    if not MINIMUM_SAMPLES <= value <= MAXIMUM_SAMPLES:
        raise ValueError(f"samples must be between {MINIMUM_SAMPLES} and {MAXIMUM_SAMPLES}")
    return value


def _to_mib(value_in_bytes: int) -> float:
    return round(value_in_bytes / MIB, 3)


def _difference(first: float | None, second: float | None) -> float | None:
    return None if first is None or second is None else round(second - first, 3)


def _optional_number(value: object, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    return float(value)


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    return value
