from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, replace

from benchmark.regions.measure import run_trial
from benchmark.regions.schema import DEFAULT_RUNS, DEFAULT_WARMUP, TrialSetup


def build_parser() -> argparse.ArgumentParser:
    """Build the command line parser for the synthetic region benchmark."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.regions",
        description="Compare full-window and regional text recognition on generated windows with macOS Vision.",
    )
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="measured runs per scale")
    parser.add_argument("--warmup", type=int, default=DEFAULT_WARMUP, help="warm-up runs per scale")
    return parser


def main(argv: Sequence[str] | None = None, *, setup: TrialSetup | None = None) -> int:
    """Print the compact aggregate trial summary as JSON."""
    parser = build_parser()
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    if options.warmup < 0:
        parser.error("--warmup must not be negative")

    base = setup if setup is not None else TrialSetup()
    selected = replace(base, runs=options.runs, warm_up_runs=options.warmup)
    summary = run_trial(selected)
    print(json.dumps(asdict(summary), ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
