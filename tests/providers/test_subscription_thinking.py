from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.progress.messages import NO_EFFECT
from runtime.providers.catalogue import settings_for
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider
from runtime.providers.program import ProgramProvider
from tests.providers.test_subscription_choice import (
    CHATGPT_SETTINGS,
    CLAUDE_EVENTS,
    CODEX_EVENTS,
    HAIKU,
    SequentialRunner,
    provider_for,
)
from tests.support.providers_fakes import FakeProcess, installed_only

SETBACK = ["press #4", NO_EFFECT]

Build = Callable[[ProgramProvider], Dispatch]


@pytest.fixture
def dispatch_over(tmp_path: Path) -> Iterator[Build]:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))

    yield lambda provider: Dispatch(provider.brain(), Controls(Policy(), Allowance(path), measurement, lambda: True))

    measurement.close()


def runs(events: list[str], count: int) -> SequentialRunner:
    return SequentialRunner([FakeProcess(lines=events) for _ in range(count)])


def effort_of(argv: list[str]) -> str:
    return argv[argv.index("--effort") + 1]


def test_the_claude_program_thinks_after_a_setback_and_not_on_the_rest(dispatch_over: Build, tmp_path: Path) -> None:
    runner = runs(CLAUDE_EVENTS, 3)
    dispatch = dispatch_over(provider_for("claude", runner, tmp_path))

    for history in ([], SETBACK, [*SETBACK, "press #5"]):
        list(dispatch.plan("en", "press the button", None, history))

    assert [effort_of(argv) for argv, _, _ in runner.calls] == ["low", "medium", "low"]
    assert len({argv[argv.index("--model") + 1] for argv, _, _ in runner.calls}) == 1


def test_the_codex_program_thinks_after_a_setback_and_not_on_the_rest(dispatch_over: Build, tmp_path: Path) -> None:
    runner = runs(CODEX_EVENTS, 2)
    dispatch = dispatch_over(provider_for("chatgpt", runner, tmp_path))

    for history in ([], SETBACK):
        list(dispatch.plan("en", "press the button", None, history))

    assert ['model_reasoning_effort="low"' in argv for argv, _, _ in runner.calls] == [True, False]
    assert ['model_reasoning_effort="medium"' in argv for argv, _, _ in runner.calls] == [False, True]


def test_a_turn_that_thinks_leaves_the_waiting_program_to_a_turn_that_does_not(
    dispatch_over: Build, tmp_path: Path,
) -> None:
    runner = runs(CLAUDE_EVENTS, 2)
    dispatch = dispatch_over(provider_for("claude", runner, tmp_path))
    dispatch.warm()

    list(dispatch.plan("en", "press the button", None, SETBACK))
    assert [effort_of(argv) for argv, _, _ in runner.calls] == ["low", "medium"]

    list(dispatch.plan("en", "press the button", None, []))
    assert len(runner.calls) == 2


def test_a_model_that_takes_no_effort_is_not_given_one_after_a_setback(dispatch_over: Build, tmp_path: Path) -> None:
    runner = runs(CLAUDE_EVENTS, 1)
    settings = replace(settings_for("claude"), model=HAIKU)
    provider = ClaudeProvider(settings, which=installed_only(settings.binary), runner=runner, cwd=str(tmp_path),
                              sees_content=True)

    list(dispatch_over(provider).plan("en", "press the button", None, SETBACK))

    assert "--effort" not in runner.calls[0][0]


def test_a_program_with_no_thinking_effort_keeps_its_own(dispatch_over: Build, tmp_path: Path) -> None:
    runner = runs(CODEX_EVENTS, 1)
    settings = replace(CHATGPT_SETTINGS, thinking_effort="")
    provider = ChatGptProvider(settings, which=installed_only(settings.binary), runner=runner, cwd=str(tmp_path),
                               sees_content=True)

    list(dispatch_over(provider).plan("en", "press the button", None, SETBACK))

    assert 'model_reasoning_effort="low"' in runner.calls[0][0]
