from __future__ import annotations

import json

from runtime.providers.catalogue import ProgramSettings
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider

from tests.support.providers_fakes import FakeProcess, FakeRunner, FakeTimer, installed_only

SETTINGS = ProgramSettings(binary="claude", model="sonnet", effort="low", timeout_in_seconds=40.0)
WARM_LINES = [json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                            "delta": {"type": "text_delta", "text": "done\n"}}}),
              json.dumps({"type": "stream_event", "event": {"type": "message_stop"}})]


def provider(runner, tmp_path, **kwargs):
    return ClaudeProvider(SETTINGS, which=installed_only("claude"), runner=runner,
                          cwd=str(tmp_path), sees_content=True, **kwargs)


def test_warm_starts_exactly_one_waiting_program(tmp_path):
    runner = FakeRunner(FakeProcess(lines=WARM_LINES))
    warm = provider(runner, tmp_path)

    warm.warm()
    warm.warm()

    assert len(runner.calls) == 1
    argv = runner.calls[0][0]
    assert argv[0] == "/opt/bin/claude"
    assert argv[argv.index("--input-format") + 1] == "stream-json"
    assert argv[argv.index("--model") + 1] == "sonnet"


def test_the_waiting_program_is_used_once_and_then_a_fresh_one_starts(tmp_path):
    process = FakeProcess(lines=WARM_LINES)
    runner = FakeRunner(process)
    warm = provider(runner, tmp_path)
    warm.warm()

    actions = [action.line() for action in warm.brain().plan("es", "andá", None, [])]

    assert actions == ["done"]
    assert len(runner.calls) == 1
    assert process.sent and '"type": "user"' in process.sent[0]

    list(warm.brain().plan("es", "andá", None, []))

    assert len(runner.calls) == 2


def test_a_stale_waiting_program_is_killed_and_not_used(tmp_path):
    now = [0.0]
    process = FakeProcess(lines=WARM_LINES)
    runner = FakeRunner(process)
    warm = provider(runner, tmp_path, clock=lambda: now[0])
    warm.warm()
    now[0] = 21.0

    list(warm.brain().plan("es", "andá", None, []))

    assert process.stopped is True
    assert len(runner.calls) == 2


def test_the_waiting_program_is_killed_on_its_timer_when_unused(tmp_path):
    timers = []

    def make_timer(interval, function):
        timer = FakeTimer(interval, function)
        timers.append(timer)
        return timer

    process = FakeProcess(lines=WARM_LINES)
    warm = provider(FakeRunner(process), tmp_path, timer=make_timer)
    warm.warm()

    assert timers[0].interval == 20.0
    assert process.stopped is False

    timers[0].fire()

    assert process.stopped is True


def test_taking_the_waiting_program_cancels_its_timer(tmp_path):
    timers = []

    def make_timer(interval, function):
        timer = FakeTimer(interval, function)
        timers.append(timer)
        return timer

    warm = provider(FakeRunner(FakeProcess(lines=WARM_LINES)), tmp_path, timer=make_timer)
    warm.warm()

    list(warm.brain().plan("es", "andá", None, []))

    assert timers[0].cancelled is True


def test_a_provider_without_a_waiting_program_does_nothing():
    runner = FakeRunner(FakeProcess())
    chatgpt = ChatGptProvider(ProgramSettings(binary="codex", model="gpt-reserve", effort="low",
                                              timeout_in_seconds=60.0),
                              which=installed_only("codex"), runner=runner)

    chatgpt.warm()

    assert runner.calls == []
