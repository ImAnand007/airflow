from __future__ import annotations

import pytest

from tools.checks.stress import build_round_command
from tools.checks.stress_round import child_main


@pytest.mark.parametrize(
    ("exit_code", "expected_status"),
    [
        (pytest.ExitCode.OK, 0),
        (pytest.ExitCode.TESTS_FAILED, 1),
        (pytest.ExitCode.USAGE_ERROR, 4),
        (pytest.ExitCode.NO_TESTS_COLLECTED, 5),
    ],
)
def test_child_main_forwards_interval_and_arguments_and_returns_exit_code(
    exit_code: pytest.ExitCode,
    expected_status: int,
) -> None:
    received_arguments: list[list[str]] = []
    received_intervals: list[float] = []

    def fake_pytest(arguments: list[str]) -> int:
        received_arguments.append(list(arguments))
        return exit_code

    def fake_set_interval(interval: float) -> None:
        received_intervals.append(interval)

    status = child_main(
        ["0.000001", "-q", "tests/example.py"],
        test=fake_pytest,
        set_interval=fake_set_interval,
    )

    assert status == expected_status
    assert received_intervals == [0.000001]
    assert received_arguments == [["-q", "tests/example.py"]]


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["0.000001"],
        ["0.000001", "-q"],
        ["0.000001", "-p", "no:cacheprovider"],
        ["0.000002", "tests/example.py"],
        ["not-a-float", "tests/example.py"],
    ],
)
def test_child_main_rejects_missing_selection_or_disallowed_interval(
    argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[str] = []

    def fake_pytest(arguments: list[str]) -> int:
        calls.append("pytest")
        return 0

    def fake_set_interval(interval: float) -> None:
        calls.append("set_interval")

    status = child_main(argv, test=fake_pytest, set_interval=fake_set_interval)
    captured = capsys.readouterr()

    assert status == 2
    assert calls == []
    assert "error:" in captured.err


def test_build_round_command_runs_the_child_module() -> None:
    command = build_round_command(210000)

    assert command[1:4] == ["-B", "-m", "tools.checks.stress_round"]
    assert "-c" not in command
    assert command[-1].endswith(".py")
