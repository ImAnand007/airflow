from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from benchmark.comparison import Sample

LATENCY_METRIC = "ms_first_action"
COST_METRIC = "cost_usd"
SETUP_FAILURE_STAGE = "setup_failed"
MEDIAN_PERCENT = 50.0
P90_PERCENT = 90.0

Key = tuple[str, str]


@dataclass(frozen=True)
class Candidate:
    name: str
    runs: tuple[tuple[Sample, ...], ...]


@dataclass(frozen=True)
class CandidateSummary:
    name: str
    task_count: int
    stable_successes: int
    scored_runs: int
    successes: int
    setup_failures: int
    latency_values: tuple[float, ...]
    total_cost_usd: float | None

    @property
    def accuracy(self) -> float | None:
        """Successful runs over scored runs, or None when nothing was scored."""
        if self.scored_runs == 0:
            return None

        return self.successes / self.scored_runs

    @property
    def latency_median(self) -> float | None:
        """The median first-action latency in milliseconds over scored runs."""
        return percentile(self.latency_values, MEDIAN_PERCENT)

    @property
    def latency_p90(self) -> float | None:
        """The ninetieth percentile first-action latency in milliseconds over scored runs."""
        return percentile(self.latency_values, P90_PERCENT)

    @property
    def cost_per_success(self) -> float | None:
        """Total cost over successful runs, or None when either side is unknown."""
        if self.total_cost_usd is None or self.successes == 0:
            return None

        return self.total_cost_usd / self.successes


@dataclass(frozen=True)
class PairSummary:
    left: str
    right: str
    wins: int
    losses: int
    ties: int
    incomparable: int


def key_of(sample: Sample) -> Key:
    """The task's comparison key: its language and its id."""
    return (sample.language, sample.id)


def is_setup_failed(sample: Sample) -> bool:
    """Whether the run failed to set the stage, which is not an agent failure."""
    return sample.stage.get(SETUP_FAILURE_STAGE) == 1


def samples_by_key(candidate: Candidate) -> dict[Key, tuple[Sample, ...]]:
    """Group one candidate's samples by task key, one sample per run.

    Args:
        candidate: A named model with one sequence of samples per run.

    Returns:
        The samples of each task, in run order.

    Raises:
        ValueError: If a run repeats a task or omits one that another run reported.
    """
    collected: dict[Key, list[Sample]] = {}

    for run in candidate.runs:
        seen: set[Key] = set()
        for sample in run:
            key = key_of(sample)
            if key in seen:
                raise ValueError(f"{candidate.name}: one run reports the same task twice")
            seen.add(key)
            collected.setdefault(key, []).append(sample)

    run_count = len(candidate.runs)
    for samples in collected.values():
        if len(samples) != run_count:
            raise ValueError(f"{candidate.name}: a task is missing from one of the runs")

    return {key: tuple(samples) for key, samples in collected.items()}


def shared_task_keys(candidates: Sequence[Candidate]) -> tuple[Key, ...]:
    """The task keys every candidate covers, or a failure when the coverage differs.

    Args:
        candidates: Every named model to compare.

    Returns:
        The shared keys, sorted.

    Raises:
        ValueError: If the candidates do not report exactly the same set of tasks.
    """
    indexes = [samples_by_key(candidate) for candidate in candidates]
    reference = frozenset(indexes[0])

    if any(frozenset(index) != reference for index in indexes[1:]):
        raise ValueError("the candidates do not cover the same set of tasks")

    return tuple(sorted(reference))


def summarize_candidate(candidate: Candidate, keys: Sequence[Key]) -> CandidateSummary:
    """One candidate's successes, accuracy, latency and cost over the shared tasks.

    Args:
        candidate: The named model with its runs.
        keys: The task keys every candidate covers.

    Returns:
        The summary, with setup failures kept apart from agent failures.
    """
    by_key = samples_by_key(candidate)
    stable_successes = 0
    scored_runs = 0
    successes = 0
    setup_failures = 0
    latencies: list[float] = []
    costs: list[float | None] = []

    for key in keys:
        samples = by_key[key]
        if all(sample.ok is True for sample in samples):
            stable_successes += 1

        for sample in samples:
            if is_setup_failed(sample):
                setup_failures += 1
                continue
            if sample.ok is None:
                continue

            scored_runs += 1
            successes += int(sample.ok)
            costs.append(sample.outcome.get(COST_METRIC))
            latency = sample.outcome.get(LATENCY_METRIC)
            if latency is not None:
                latencies.append(latency)

    return CandidateSummary(name=candidate.name, task_count=len(keys),
                            stable_successes=stable_successes, scored_runs=scored_runs,
                            successes=successes, setup_failures=setup_failures,
                            latency_values=tuple(latencies), total_cost_usd=sum_or_unknown(costs))


def compare_pair(left: Candidate, right: Candidate, keys: Sequence[Key]) -> PairSummary:
    """How two candidates compare task by task, the wins and losses counted for the left one.

    Args:
        left: The candidate the wins and losses are counted for.
        right: The other candidate.
        keys: The task keys every candidate covers.

    Returns:
        The tally, with a task whose setup failed in either candidate not comparable.
    """
    left_by_key = samples_by_key(left)
    right_by_key = samples_by_key(right)
    wins = losses = ties = incomparable = 0

    for key in keys:
        left_runs = left_by_key[key]
        right_runs = right_by_key[key]
        if any(is_setup_failed(sample) for sample in (*left_runs, *right_runs)):
            incomparable += 1
            continue

        left_successes = sum(1 for sample in left_runs if sample.ok is True)
        right_successes = sum(1 for sample in right_runs if sample.ok is True)
        if left_successes > right_successes:
            wins += 1
        elif right_successes > left_successes:
            losses += 1
        else:
            ties += 1

    return PairSummary(left.name, right.name, wins, losses, ties, incomparable)


def sum_or_unknown(values: Sequence[float | None]) -> float | None:
    """The sum only when every value is known, otherwise None, so an unknown cost stays unknown."""
    if not values or any(value is None for value in values):
        return None

    return math.fsum(value for value in values if value is not None)


def percentile(values: Sequence[float], percent: float) -> float | None:
    """A percentile with linear interpolation, rounded to a tenth, or None without values."""
    if not values:
        return None

    ordered = sorted(values)
    rank = (percent / 100.0) * (len(ordered) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(ordered[lower], 1)

    weight = rank - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 1)


def required_percentile(values: Sequence[float], percent: float) -> float:
    """Compute the percentile of a required nonempty sample."""
    value = percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


def validate_run_options(runs: object, warm_up_runs: object) -> tuple[int, int]:
    """Return runs and warm-up counts after checking both are valid integers."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")

    if isinstance(warm_up_runs, bool) or not isinstance(warm_up_runs, int) or warm_up_runs < 0:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")

    return runs, warm_up_runs
