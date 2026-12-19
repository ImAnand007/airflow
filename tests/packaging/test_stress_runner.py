from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from tools.checks import stress
from tools.checks.stress_cases import TEST_FILES

TEST_FILE_SET = frozenset(TEST_FILES)


class FakeRunner:
    def __init__(self, outcomes: list[int | Exception] | None = None) -> None:
        self.outcomes = list(outcomes or [])
        self.commands: list[list[str]] = []
        self.options: list[dict[str, object]] = []

    def __call__(self, command: Sequence[str], **options: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(list(command))
        self.options.append(options)
        outcome = self.outcomes.pop(0) if self.outcomes else 0

        if isinstance(outcome, Exception):
            raise outcome

        return subprocess.CompletedProcess(list(command), outcome, "", "")


def _test_paths(command: Sequence[str]) -> list[str]:
    return [argument for argument in command if argument in TEST_FILE_SET]


def test_all_stress_test_files_exist_and_are_unique() -> None:
    assert len(TEST_FILES) == len(set(TEST_FILES))

    for relative_path in TEST_FILES:
        assert not Path(relative_path).is_absolute()
        assert (stress.REPOSITORY_ROOT / relative_path).is_file()


def test_shuffled_test_file_order_replays_with_the_same_seed() -> None:
    first_run = FakeRunner()
    second_run = FakeRunner()
    arguments = ["--rounds", "3", "--seed", "210001"]

    assert stress.main(arguments, run=first_run) == 0
    assert stress.main(arguments, run=second_run) == 0
    first_orders = [_test_paths(command) for command in first_run.commands]
    second_orders = [_test_paths(command) for command in second_run.commands]

    assert first_orders == second_orders
    assert first_orders[0] != list(TEST_FILES)
    assert all(sorted(order) == sorted(TEST_FILES) for order in first_orders)
    assert all(command[0] == sys.executable for command in first_run.commands)


def test_seed_overflow_is_rejected_without_running(capsys: pytest.CaptureFixture[str]) -> None:
    runner = FakeRunner()

    result = stress.main(["--rounds", "2", "--seed", str(stress.MAXIMUM_SEED)], run=runner)

    assert result == 2
    assert runner.commands == []
    assert "must stay within the seed range" in capsys.readouterr().err


def test_timeout_reports_replay_command(capsys: pytest.CaptureFixture[str]) -> None:
    timeout = subprocess.TimeoutExpired("child", stress.ROUND_TIMEOUT_IN_SECONDS)
    runner = FakeRunner([timeout])

    result = stress.main(["--rounds", "1", "--seed", "77"], run=runner)
    captured = capsys.readouterr()

    assert result == 1
    assert "timed out" in captured.err
    assert "python -m tools.checks.stress --rounds 1 --seed 77" in captured.err


def test_start_error_reports_replay_command(capsys: pytest.CaptureFixture[str]) -> None:
    runner = FakeRunner([OSError("cannot start")])

    result = stress.main(["--rounds", "1", "--seed", "78"], run=runner)
    captured = capsys.readouterr()

    assert result == 1
    assert "could not start" in captured.err
    assert "python -m tools.checks.stress --rounds 1 --seed 78" in captured.err


def test_nonzero_exit_stops_remaining_rounds(capsys: pytest.CaptureFixture[str]) -> None:
    runner = FakeRunner([0, 3, 0])

    result = stress.main(["--rounds", "4", "--seed", "90"], run=runner)
    captured = capsys.readouterr()

    assert result == 1
    assert len(runner.commands) == 2
    assert "failed with exit status 3" in captured.err
    assert "python -m tools.checks.stress --rounds 1 --seed 91" in captured.err


def test_round_options_set_offline_environment_and_timeout() -> None:
    runner = FakeRunner()

    result = stress.main(["--rounds", "2", "--seed", "120"], run=runner)

    assert result == 0
    assert len(runner.options) == 2

    for offset, options in enumerate(runner.options):
        environment = options["env"]
        assert isinstance(environment, dict)
        assert environment is not os.environ
        assert options["cwd"] == stress.REPOSITORY_ROOT
        assert options["shell"] is False
        assert options["check"] is False
        assert options["timeout"] == stress.ROUND_TIMEOUT_IN_SECONDS
        assert environment["PYTHONHASHSEED"] == str(120 + offset)
        assert all(environment[name] == expected for name, expected in stress.OFFLINE_ENVIRONMENT.items())
