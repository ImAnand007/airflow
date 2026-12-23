from __future__ import annotations

import json

import pytest

from runtime import wire
from runtime.callrecord import count_cloud_call, record_call
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.live_types import LiveReport
from runtime.planner import Call
from runtime.session_types import Report
from runtime.spentnote import spent_fields
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession
from tests.protocol.test_state_flags import make_server, states


def _finished(*calls: Call, is_cloud: bool = True) -> LiveReport:
    report = Report(lang="en", transcript="do the thing")
    for call in calls:
        record_call(report, call)
        if is_cloud:
            count_cloud_call(report, call)

    return LiveReport(brain_calls=report.brain_calls, cloud_calls=report.cloud_calls, cost_usd=report.cost_usd)


def _tokens(provider: str, model: str) -> Call:
    return Call(provider=provider, model=model, prompt_tokens=1_000, completion_tokens=1_000, usage_reported=True)


def test_a_command_solved_on_this_mac_says_nothing_of_a_model_or_a_cost() -> None:
    assert spent_fields(LiveReport()) == {}
    assert spent_fields(_finished(_tokens("local", "local"), is_cloud=False)) == {}


def test_a_cloud_command_names_the_model_of_most_of_its_turns_and_the_cost_of_all() -> None:
    report = _finished(Call(provider="openrouter", model="fast", cost_usd=0.01),
                       Call(provider="openrouter", model="strong", cost_usd=0.2),
                       Call(provider="openrouter", model="fast", cost_usd=0.01))

    assert spent_fields(report) == {"spent": wire.Spent("fast", 0.22)}


@pytest.mark.parametrize(("calls", "expected"), [
    ((_tokens("groq", "open-model"),), wire.Spent("open-model", None, True)),
    ((_tokens("anthropic", "claude-opus-5-5"),), wire.Spent("claude-opus-5-5", 0.024)),
    ((_tokens("claude", "sonnet"),), wire.Spent("sonnet")),
    ((Call(provider="openai", model="refused"),), wire.Spent("refused")),
])
def test_a_cost_is_told_when_it_is_known_and_said_unknown_only_when_there_was_one(
        calls: tuple[Call, ...], expected: wire.Spent) -> None:
    assert spent_fields(_finished(*calls)) == {"spent": expected}


def test_what_a_command_spent_rides_the_state_that_ends_it_and_no_other() -> None:
    server, records = make_server()
    spent = wire.Spent("fast", 0.5)

    server._on_event("state", {"value": "idle", "spent": spent})
    server._on_event("state", {"value": "listening"})

    assert states(records) == [wire.State("idle", spent=spent), wire.State("listening")]


def test_an_unknown_cost_crosses_without_a_figure() -> None:
    line = wire.encode(wire.State("idle", spent=wire.Spent("fast", None, True)))

    assert json.loads(line)["spent"] == {"model": "fast", "cost_unknown": True}
    assert wire.decode(line) == wire.State("idle", spent=wire.Spent("fast", None, True))


class BilledCloud(Cloud):
    """A cloud planner whose every request costs a cent."""

    def handle(self, *arguments: object, **options: object) -> Report:
        report = super().handle(*arguments, **options)
        call = Call(provider="openrouter", model="fast", cost_usd=0.01)
        record_call(report, call)
        count_cloud_call(report, call)
        return report


def test_the_idle_that_ends_a_command_a_cloud_model_solved_tells_what_it_spent() -> None:
    said = "sort my notes by date"
    router = FakeRouter({said: [(0, "goal", BRAIN, None, said)]})
    events: list[tuple[str, dict[str, object]]] = []
    command = LiveCommand(FakeSession(), FakeExecutor(), router=router, log=lambda *_: None, cloud=BilledCloud([]),
                          on_event=lambda kind, data: events.append((kind, data)))

    command.finish(said, "en")

    assert events[-1] == ("state", {"value": "idle", "spent": wire.Spent("fast", 0.01)})
