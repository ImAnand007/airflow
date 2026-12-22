from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import httpx
import pytest

from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.providers.anthropic import AnthropicBrain
from runtime.providers.base import Brain
from runtime.providers.catalogue import ProgramSettings
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider
from runtime.providers.process import Runner
from tests.support.providers_fakes import FakeProcess, FakeTimer, installed_only

CLAUDE = ProgramSettings(binary="claude", model="sonnet", effort="low", timeout_in_seconds=40.0)
CODEX = ProgramSettings(binary="codex", model="gpt-reserve", effort="low", timeout_in_seconds=60.0)
ANSWER = [json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                        "delta": {"type": "text_delta", "text": "done\n"}}}),
          json.dumps({"type": "stream_event", "event": {"type": "message_stop"}})]

Build = Callable[..., Dispatch]


class Programs:
    def __init__(self, *processes: FakeProcess) -> None:
        self.waiting = list(processes)
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> FakeProcess:
        self.calls.append(list(argv))

        return self.waiting.pop(0)


class ClosedProcess(FakeProcess):
    def send(self, text: str) -> None:
        raise BrokenPipeError("the program is gone")


def no_backup() -> Brain:
    raise AssertionError("the backup is never started speculatively")


def refuse_to_start(argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> FakeProcess:
    raise OSError("no more processes")


@pytest.fixture
def dispatch_over(tmp_path: Path) -> Iterator[Build]:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))

    def build(brain: Brain, is_current: bool = True) -> Dispatch:
        return Dispatch(brain, Controls(Policy(), Allowance(path), measurement, lambda: is_current, no_backup))

    yield build

    measurement.close()


@pytest.fixture
def requests() -> list[httpx.Request]:
    return []


@pytest.fixture
def anthropic(requests: list[httpx.Request]) -> Iterator[AnthropicBrain]:
    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    yield AnthropicBrain(api_key="a-real-looking-key", http=client)

    client.close()


def claude_brain(programs: Runner, folder: Path) -> Brain:
    return ClaudeProvider(CLAUDE, which=installed_only("claude"), runner=programs, cwd=str(folder),
                          sees_content=True, timer=FakeTimer).brain()


def lines_of(dispatch: Dispatch) -> list[str]:
    return [action.line() for action in dispatch.plan("en", "run", None, [])]


def test_an_anthropic_account_opens_its_connection_with_no_key_and_no_body(
    dispatch_over: Build, anthropic: AnthropicBrain, requests: list[httpx.Request],
) -> None:
    dispatch_over(anthropic).warm()

    assert [request.method for request in requests] == ["GET"]
    assert requests[0].url.host == "api.anthropic.com"
    assert requests[0].content == b""
    assert "x-api-key" not in requests[0].headers and "authorization" not in requests[0].headers


def test_a_retired_anthropic_account_is_never_contacted(
    dispatch_over: Build, anthropic: AnthropicBrain, requests: list[httpx.Request],
) -> None:
    dispatch_over(anthropic, is_current=False).warm()

    assert requests == []


def test_an_anthropic_connection_that_cannot_be_opened_does_not_raise(dispatch_over: Build) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to the endpoint")

    client = httpx.Client(transport=httpx.MockTransport(fail))
    try:
        dispatch_over(AnthropicBrain(api_key="fake", http=client)).warm()
    finally:
        client.close()


def test_a_claude_subscription_answers_its_first_turn_with_the_program_that_was_waiting(
    dispatch_over: Build, tmp_path: Path,
) -> None:
    programs = Programs(FakeProcess(lines=ANSWER))
    dispatch = dispatch_over(claude_brain(programs, tmp_path))

    dispatch.warm()
    assert len(programs.calls) == 1
    assert "stream-json" in programs.calls[0] and "run" not in programs.calls[0]

    assert lines_of(dispatch) == ["done"]
    assert len(programs.calls) == 1


def test_a_retired_subscription_starts_no_program(dispatch_over: Build, tmp_path: Path) -> None:
    programs = Programs(FakeProcess(lines=ANSWER))

    dispatch_over(claude_brain(programs, tmp_path), is_current=False).warm()

    assert programs.calls == []


def test_a_program_with_no_waiting_mode_is_not_started_early(dispatch_over: Build, tmp_path: Path) -> None:
    programs = Programs(FakeProcess())
    provider = ChatGptProvider(CODEX, which=installed_only("codex"), runner=programs, cwd=str(tmp_path),
                               sees_content=True)

    dispatch_over(provider.brain()).warm()

    assert programs.calls == []


def test_a_program_that_cannot_start_early_does_not_raise(dispatch_over: Build, tmp_path: Path) -> None:
    dispatch_over(claude_brain(refuse_to_start, tmp_path)).warm()


@pytest.mark.parametrize("lost", [FakeProcess(), ClosedProcess()], ids=["ended", "closed"])
def test_a_waiting_program_that_died_is_replaced_by_a_fresh_one(
    dispatch_over: Build, tmp_path: Path, lost: FakeProcess,
) -> None:
    programs = Programs(lost, FakeProcess(lines=ANSWER))
    dispatch = dispatch_over(claude_brain(programs, tmp_path))
    dispatch.warm()

    assert lines_of(dispatch) == ["done"]
    assert lost.stopped is True
    assert "--input-format" in programs.calls[0] and "--input-format" not in programs.calls[1]
