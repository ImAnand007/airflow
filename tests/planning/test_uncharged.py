from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError, OverBudget
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain
from runtime.providers.anthropic import AnthropicBrain

LIMITED = Policy(limit_cents=500)
USAGE = {"prompt_tokens": 10, "completion_tokens": 2, "cost": 0.0001}
UNPRICED = "groq"      # an account whose models have no known price

Outcome = Exception | int | str
Build = Callable[..., VisualDispatch]


def chat_reply(text: str, reason: str = "stop", usage: dict[str, object] | None = USAGE) -> str:
    events: list[dict[str, object]] = [{"choices": [{"delta": {"content": text}, "finish_reason": reason}]}]
    if usage is not None:
        events.append({"choices": [], "usage": usage})

    return "".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n"


@pytest.fixture
def limited(tmp_path: Path) -> Iterator[Build]:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    clients: list[httpx.Client] = []

    def build(*outcomes: Outcome, is_native: bool = False, provider: str = "openrouter") -> VisualDispatch:
        left = list(outcomes)

        def respond(request: httpx.Request) -> httpx.Response:
            outcome = left.pop(0)
            if isinstance(outcome, Exception):
                raise outcome

            return httpx.Response(outcome) if isinstance(outcome, int) else httpx.Response(200, text=outcome)

        clients.append(httpx.Client(transport=httpx.MockTransport(respond)))
        brain = AnthropicBrain(api_key="fake", http=clients[-1]) if is_native else ChatBrain(provider, api_key="fake")
        brain.http = clients[-1]
        dispatch = VisualDispatch(brain, Controls(LIMITED, Allowance(path), measurement, lambda: True))
        dispatch.resend_pauses = (0.0,)

        return dispatch

    yield build

    measurement.close()
    for client in clients:
        client.close()


def verbs(dispatch: VisualDispatch) -> list[str]:
    return [action.verb for action in dispatch.plan("en", "request", None, [])]


@pytest.mark.parametrize("failure", [httpx.ConnectError("lost"), httpx.ConnectTimeout("hung"), 503])
def test_a_request_that_was_never_taken_leaves_the_monthly_limit_usable(limited: Build, failure: Outcome) -> None:
    dispatch = limited(failure, chat_reply("done\n"))

    assert verbs(dispatch) == ["done"]


@pytest.mark.parametrize("failure", [httpx.ConnectError("lost"), 404])
def test_a_refused_anthropic_request_leaves_the_monthly_limit_usable(limited: Build, failure: Outcome) -> None:
    dispatch = limited(failure, failure, is_native=True)

    with pytest.raises(BrainError):
        verbs(dispatch)

    assert dispatch.controls.allowance.reserve(LIMITED)


def test_a_request_that_went_silent_may_have_been_charged_and_pauses_the_limit(limited: Build) -> None:
    dispatch = limited(httpx.ReadTimeout("silent"), chat_reply("done\n"), provider=UNPRICED)

    with pytest.raises(OverBudget):
        verbs(dispatch)


def test_a_refusal_after_a_reply_of_unknown_cost_still_pauses_the_limit(limited: Build) -> None:
    dispatch = limited(chat_reply("press", "length", usage=None), 404, provider=UNPRICED)

    with pytest.raises(BrainError):
        verbs(dispatch)

    with pytest.raises(OverBudget):
        dispatch.controls.allowance.reserve(LIMITED)
