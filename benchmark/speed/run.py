from __future__ import annotations

import argparse
import json
import os
import random
from dataclasses import asdict
from pathlib import Path

from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedBrain, SimulatedExecutor, SimulatedReader, SimulatedUsage
from benchmark.speed.scenarios import all_scenarios
from benchmark.speed.schema import Scenario, Timings
from runtime.session import Report, Session

OVERHEAD_BOUND_MS = 6000.0
JITTER = 0.15
DEFAULT_OUT = "benchmark/out/speed.json"
SCENARIO_WIDTH = 24


class SpeedSession(Session):
    def _write(self, rep: Report) -> None:
        """Keep the report in memory only; a run writes nothing."""
        pass


def measure(scenario: Scenario, *, runs: int, seed: int, first_line_ms: float, line_gap_ms: float,
            app_delay_ms: float) -> list[Timings]:
    """Run one scenario `runs` times and return the timings of every run."""
    return [_measure_once(scenario, run, seed, first_line_ms, line_gap_ms, app_delay_ms)
            for run in range(runs)]


def summarize(timings: list[Timings]) -> dict:
    """The p50 and p95 of every clock, and how the runs ended."""
    return {
        "runs": len(timings),
        "success_share": round(sum(1 for t in timings if t.success) / len(timings), 3),
        "planner_calls": timings[0].planner_calls,
        "actions": timings[0].actions,
        "first_action_ms": _percentiles([t.first_action_ms for t in timings]),
        "done_ms": _percentiles([t.done_ms for t in timings]),
        "first_action_overhead_ms": _percentiles([t.first_action_overhead_ms for t in timings]),
        "done_overhead_ms": _percentiles([t.done_overhead_ms for t in timings]),
    }


def main(argv: list[str] | None = None) -> int:
    """Run every scenario, write the raw runs and print the two summary tables."""
    args = _parse_args(argv)
    os.environ["FREEFALL_WORLD"] = "0"       # made-up tasks teach nothing to this Mac
    reports = {scenario.name: measure(scenario, runs=args.runs, seed=args.seed,
                                      first_line_ms=args.first_line_ms, line_gap_ms=args.line_gap_ms,
                                      app_delay_ms=args.app_delay_ms)
               for scenario in all_scenarios()}
    summaries = {name: summarize(timings) for name, timings in reports.items()}

    _write_json(Path(args.out), args, reports, summaries)
    _print_tables(summaries)
    print(f"\nraw runs written to {args.out}")
    return 0


def _measure_once(scenario: Scenario, run: int, seed: int, first_line_ms: float, line_gap_ms: float,
                  app_delay_ms: float) -> Timings:
    jitter = random.Random(f"{seed}:{scenario.name}:{run}")
    first_line = _jittered(jitter, first_line_ms)
    line_gap = _jittered(jitter, line_gap_ms)
    clock, usage = SimulatedClock(), SimulatedUsage()
    app = SimulatedApp(scenario.app, clock=clock)
    reader = SimulatedReader(app, clock)
    executor = SimulatedExecutor(app, clock, usage, app_delay_ms)
    brain = SimulatedBrain(scenario.replies, clock, usage, first_line, line_gap)
    session = SpeedSession(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
    session.monotonic = clock.now

    started_at = clock.now()
    executor.started_at = started_at
    report = session.handle(scenario.request, scenario.lang)
    done_ms = round((clock.now() - started_at) * 1000.0, 1)
    return Timings(first_action_ms=executor.first_action_ms, done_ms=done_ms, planner_calls=brain.calls,
                   pictures=report.pictures, rounds=brain.calls,
                   success=bool(report.finished and not report.error and not report.stopped and executor.ran),
                   actions=len(executor.ran), model_ms=round(usage.model_ms, 1), app_ms=round(usage.app_ms, 1),
                   model_ms_before_first_action=round(executor.model_ms_at_first_action, 1))


def _jittered(jitter: random.Random, milliseconds: float) -> float:
    return round(milliseconds * (1.0 + jitter.uniform(-JITTER, JITTER)), 3)


def _percentiles(values: list[float | None]) -> dict:
    kept = sorted(value for value in values if value is not None)
    if not kept:
        return {"p50_ms": None, "p95_ms": None, "samples": 0}

    return {"p50_ms": _nearest_rank(kept, 0.50), "p95_ms": _nearest_rank(kept, 0.95), "samples": len(kept)}


def _nearest_rank(sorted_values: list[float], fraction: float) -> float:
    index = min(len(sorted_values) - 1, round(fraction * (len(sorted_values) - 1)))

    return round(sorted_values[index], 1)


def _cell(summary: dict, clock: str, fraction: str) -> str:
    value = summary[clock].get(fraction)
    return "  n/a" if value is None else f"{value:6.1f}"


def _print_tables(summaries: dict) -> None:
    print(f"{'scenario':<{SCENARIO_WIDTH}}{'first p50':>10}{'first p95':>10}{'done p50':>10}{'done p95':>10}"
          f"{'calls':>6}{'acts':>6}{'ok':>6}")
    for name, summary in summaries.items():
        print(f"{name:<{SCENARIO_WIDTH}}"
              f"{_cell(summary, 'first_action_ms', 'p50_ms'):>10}{_cell(summary, 'first_action_ms', 'p95_ms'):>10}"
              f"{_cell(summary, 'done_ms', 'p50_ms'):>10}{_cell(summary, 'done_ms', 'p95_ms'):>10}"
              f"{summary['planner_calls']:>6}{summary['actions']:>6}{summary['success_share']:>6.2f}")
    print("\noverhead, the simulated model and app time removed (ms)")
    print(f"{'scenario':<{SCENARIO_WIDTH}}{'first p50':>10}{'first p95':>10}{'done p50':>10}{'done p95':>10}")
    for name, summary in summaries.items():
        print(f"{name:<{SCENARIO_WIDTH}}"
              f"{_cell(summary, 'first_action_overhead_ms', 'p50_ms'):>10}"
              f"{_cell(summary, 'first_action_overhead_ms', 'p95_ms'):>10}"
              f"{_cell(summary, 'done_overhead_ms', 'p50_ms'):>10}"
              f"{_cell(summary, 'done_overhead_ms', 'p95_ms'):>10}")


def _write_json(path: Path, args: argparse.Namespace, reports: dict, summaries: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"options": vars(args),
                "overhead_bound_ms": OVERHEAD_BOUND_MS,
                "scenarios": {name: {"summary": summaries[name],
                                     "runs": [asdict(timing) for timing in timings]}
                              for name, timings in reports.items()}}
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="benchmark.speed", description="Offline speed benchmark of the loop.")
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--first-line-ms", type=float, default=600.0)
    parser.add_argument("--line-gap-ms", type=float, default=40.0)
    parser.add_argument("--app-delay-ms", type=float, default=20.0)
    parser.add_argument("--out", default=DEFAULT_OUT)
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())
