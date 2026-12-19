from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from .stress_cases import TEST_FILES

DEFAULT_ROUNDS = 5
DEFAULT_SEED = 210000
MINIMUM_ROUNDS = 1
MAXIMUM_ROUNDS = 500
MINIMUM_SEED = 1
MAXIMUM_SEED = 1_000_000_000
ROUND_TIMEOUT_IN_SECONDS = 180
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SWITCH_INTERVALS = (0.000001, 0.000005, 0.00002, 0.0001, 0.0005, 0.001, 0.005, 0.02)
PYTEST_ARGUMENTS = (
    "-q", "-p", "no:cacheprovider", "-o", "faulthandler_timeout=60",
    "-W", "error::pytest.PytestUnhandledThreadExceptionWarning",
    "-W", "error::pytest.PytestUnraisableExceptionWarning",
)
OFFLINE_ENVIRONMENT = {
    "PYTHONDONTWRITEBYTECODE": "1", "FREEFALL_CLOUD": "0",
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "FREEFALL_MODELS_OFFLINE": "1",
}

Runner = Callable[..., subprocess.CompletedProcess[str]]


def parse_settings(argv: list[str] | None) -> tuple[int, int]:
    """Parse and validate command line arguments."""
    parser = argparse.ArgumentParser(prog="python -m tools.checks.stress")
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    arguments = parser.parse_args(argv)
    validate_sequence(arguments.rounds, arguments.seed)

    return arguments.rounds, arguments.seed


def validate_sequence(rounds: int, seed: int) -> None:
    """Validate all rounds and derived seeds before running anything."""
    if not MINIMUM_ROUNDS <= rounds <= MAXIMUM_ROUNDS:
        raise ValueError(f"rounds must be between {MINIMUM_ROUNDS} and {MAXIMUM_ROUNDS}")
    if not MINIMUM_SEED <= seed <= MAXIMUM_SEED:
        raise ValueError(f"seed must be between {MINIMUM_SEED} and {MAXIMUM_SEED}")
    if not MINIMUM_SEED <= seed + rounds - 1 <= MAXIMUM_SEED:
        raise ValueError("seed plus round offset must stay within the seed range")


def shuffle_test_files(round_seed: int) -> list[str]:
    """Return TEST_FILES shuffled deterministically for one round."""
    files = list(TEST_FILES)
    random.Random(round_seed).shuffle(files)

    return files


def switch_interval(round_seed: int) -> float:
    """Return the interpreter switch interval for one round."""
    return SWITCH_INTERVALS[round_seed % len(SWITCH_INTERVALS)]


def build_round_command(round_seed: int) -> list[str]:
    """Build the child interpreter command for one round."""
    pytest_arguments = [*PYTEST_ARGUMENTS, *shuffle_test_files(round_seed)]
    return [
        sys.executable, "-B", "-m", "tools.checks.stress_round",
        str(switch_interval(round_seed)), *pytest_arguments,
    ]


def build_environment(round_seed: int) -> dict[str, str]:
    """Return the offline child environment for one round."""
    environment = os.environ.copy()
    environment.update(OFFLINE_ENVIRONMENT)
    environment["PYTHONHASHSEED"] = str(round_seed)

    return environment


def report_failure(message: str, round_seed: int) -> int:
    """Print a failure message and its replay command, returning failure status."""
    print(message, file=sys.stderr)
    print(f"python -m tools.checks.stress --rounds 1 --seed {round_seed}", file=sys.stderr)

    return 1


def run_round(index: int, round_seed: int, run: Runner) -> int | None:
    """Run one round and return failure status, or None when it passes."""
    command = build_round_command(round_seed)
    try:
        completed = run(
            command,
            cwd=REPOSITORY_ROOT,
            env=build_environment(round_seed),
            shell=False,
            check=False,
            timeout=ROUND_TIMEOUT_IN_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return report_failure(f"round {index + 1} timed out after {ROUND_TIMEOUT_IN_SECONDS} seconds", round_seed)
    except OSError as error:
        return report_failure(f"round {index + 1} could not start: {error}", round_seed)
    if completed.returncode != 0:
        return report_failure(f"round {index + 1} failed with exit status {completed.returncode}", round_seed)

    return None


def main(argv: list[str] | None = None, *, run: Runner = subprocess.run) -> int:
    """Run shuffled test rounds and stop on the first failure."""
    try:
        rounds, seed = parse_settings(argv)
    except SystemExit as error:
        return error.code if isinstance(error.code, int) else 2
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    for index in range(rounds):
        round_seed = seed + index
        interval = switch_interval(round_seed)
        print(f"round {index + 1}/{rounds} seed {round_seed} interval {interval}", flush=True)
        failure_status = run_round(index, round_seed, run)
        if failure_status is not None:
            return failure_status

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
