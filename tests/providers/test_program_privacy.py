from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from runtime.planner import BrainError
from runtime.providers.catalogue import ProgramSettings
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider
from runtime.providers.process import Runner
from runtime.providers.program import ProgramBrain

from tests.support.providers_fakes import FakeProcess, FakeRunner, FakeTimer, installed_only

CLAUDE_SETTINGS = ProgramSettings(binary="claude", model="sonnet", effort="low", timeout_in_seconds=40.0)
CODEX_SETTINGS = ProgramSettings(binary="codex", model="gpt-reserve", effort="low", timeout_in_seconds=60.0)
FAILURES = (
    pytest.param(OSError("SECRET-OS"), id="os"),
    pytest.param(UnicodeError("SECRET-UNICODE"), id="unicode"),
    pytest.param(ValueError("SECRET-VALUE"), id="value"),
)


class FailingRunner:
    def __init__(self, failure: BaseException) -> None:
        self._failure = failure

    def __call__(self, argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> FakeProcess:
        raise self._failure


class FailingSendProcess(FakeProcess):
    def __init__(self, failure: BaseException) -> None:
        super().__init__()
        self._failure = failure

    def send(self, text: str) -> None:
        raise self._failure


class FailingLinesProcess(FakeProcess):
    def __init__(self, failure: BaseException, lines: Sequence[str] = ()) -> None:
        super().__init__(lines=lines)
        self._failure = failure

    def lines(self) -> Iterator[str]:
        yield from super().lines()
        raise self._failure


def codex_brain(runner: Runner, tmp_path: Path) -> ProgramBrain:
    provider = ChatGptProvider(CODEX_SETTINGS, which=installed_only("codex"), runner=runner,
                               cwd=str(tmp_path), sees_content=True)

    return provider.brain()


def warm_claude(process: FakeProcess, tmp_path: Path) -> ProgramBrain:
    provider = ClaudeProvider(CLAUDE_SETTINGS, which=installed_only("claude"), runner=FakeRunner(process),
                              cwd=str(tmp_path), sees_content=True,
                              timer=lambda interval, function: FakeTimer(interval, function))
    provider.warm()

    return provider.brain()


def codex_message(text: str) -> str:
    return json.dumps({"type": "item.updated", "item": {"id": "message", "type": "agent_message", "text": text}})


@pytest.mark.parametrize("failure", FAILURES)
def test_a_runner_startup_failure_is_a_safe_generic_error(failure: BaseException, tmp_path: Path) -> None:
    brain = codex_brain(FailingRunner(failure), tmp_path)

    with pytest.raises(BrainError) as raised:
        list(brain.plan("en", "SECRET-REQUEST", None, []))

    assert str(raised.value) == "the chatgpt program failed"
    assert "SECRET" not in str(raised.value)


@pytest.mark.parametrize("failure", FAILURES)
def test_a_waiting_program_send_failure_is_safe_and_stops_the_program(
    failure: BaseException, tmp_path: Path
) -> None:
    process = FailingSendProcess(failure)
    brain = warm_claude(process, tmp_path)

    with pytest.raises(BrainError) as raised:
        list(brain.plan("en", "SECRET-REQUEST", None, []))

    assert str(raised.value) == "the claude program failed"
    assert "SECRET" not in str(raised.value)
    assert process.stopped is True


@pytest.mark.parametrize("failure", FAILURES)
def test_a_process_read_failure_is_a_safe_generic_error(failure: BaseException, tmp_path: Path) -> None:
    process = FailingLinesProcess(failure)
    brain = codex_brain(FakeRunner(process), tmp_path)

    with pytest.raises(BrainError) as raised:
        list(brain.plan("en", "SECRET-REQUEST", None, []))

    assert str(raised.value) == "the chatgpt program failed"
    assert "SECRET" not in str(raised.value)
    assert process.stopped is True


def test_an_action_already_yielded_survives_a_later_process_read_failure(tmp_path: Path) -> None:
    process = FailingLinesProcess(OSError("SECRET-I/O"), lines=[codex_message("key cmd+n\n")])
    plan = codex_brain(FakeRunner(process), tmp_path).plan("en", "run", None, [])

    first = next(plan)

    assert first.line() == "key cmd+n"
    with pytest.raises(BrainError) as raised:
        next(plan)
    assert str(raised.value) == "the chatgpt program failed"
    assert "SECRET" not in str(raised.value)
    assert process.stopped is True
