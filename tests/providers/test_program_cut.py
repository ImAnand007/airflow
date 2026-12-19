from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.planner import BrainError, Call
from runtime.providers.catalogue import ProgramSettings
from runtime.providers.claude import ClaudeProvider
from runtime.providers.program import Parser, ProgramBrain

from tests.support.providers_fakes import FakeProcess, FakeRunner, FakeTimer, installed_only

SETTINGS = ProgramSettings(binary="claude", model="sonnet", effort="low", timeout_in_seconds=40.0)


class EchoParser:
    def __init__(self, call: Call) -> None:
        self.finished = True

    def feed(self, line: str) -> str:
        return line


def make_brain(process: FakeProcess, parser: Parser = EchoParser) -> ProgramBrain:
    runner = FakeRunner(process)
    return ProgramBrain("fake", "model", lambda system, request: ["fake", request], parser, runner, ".",
                        5.0, True)


def claude_delta(text: str) -> str:
    event = {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                               "delta": {"type": "text_delta", "text": text}}}
    return json.dumps(event)


def claude_stop() -> str:
    return json.dumps({"type": "stream_event", "event": {"type": "message_stop"}})


def warm_claude(process: FakeProcess, folder: Path) -> ProgramBrain:
    provider = ClaudeProvider(SETTINGS, which=installed_only("claude"), runner=FakeRunner(process),
                              cwd=str(folder), sees_content=True,
                              timer=lambda interval, function: FakeTimer(interval, function))
    provider.warm()
    return provider.brain()


def test_a_nonzero_exit_never_yields_the_trailing_unfinished_action():
    process = FakeProcess(lines=["key cmd+n\npress #1"], returncode=2, stderr="boom")
    brain = make_brain(process)
    seen = []

    with pytest.raises(BrainError) as raised:
        for action in brain.plan("es", "andá", None, []):
            seen.append(action.line())

    assert seen == ["key cmd+n"]
    assert brain.last.cut is True
    assert "unfinished line not run" in brain.last.errors[-1]
    assert "2" in str(raised.value) and "boom" not in str(raised.value)


def test_a_nonzero_exit_marks_the_call_cut_even_without_an_unfinished_line():
    process = FakeProcess(lines=["key cmd+n\n"], returncode=2, stderr="boom")
    brain = make_brain(process)
    seen = []

    with pytest.raises(BrainError):
        for action in brain.plan("es", "andá", None, []):
            seen.append(action.line())

    assert seen == ["key cmd+n"]
    assert brain.last.cut is True
    assert brain.last.errors == []


def test_a_waiting_program_missing_its_completion_event_never_yields_the_unfinished_action(tmp_path: Path):
    process = FakeProcess(lines=[claude_delta("key cmd+n\npress #1")])
    brain = warm_claude(process, tmp_path)
    seen = []

    with pytest.raises(BrainError) as raised:
        for action in brain.plan("es", "andá", None, []):
            seen.append(action.line())

    assert seen == ["key cmd+n"]
    assert brain.last.cut is True
    assert "unfinished line not run" in brain.last.errors[-1]
    assert "finished" in str(raised.value)


def test_a_waiting_program_that_completes_keeps_its_last_line_without_a_newline(tmp_path: Path):
    process = FakeProcess(lines=[claude_delta("key cmd+n\npress #1"), claude_stop()])
    brain = warm_claude(process, tmp_path)

    assert [action.line() for action in brain.plan("es", "andá", None, [])] == ["key cmd+n", "press #1"]
