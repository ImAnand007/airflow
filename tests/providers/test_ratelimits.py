from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain
from runtime.providers.base import Brain
from tests.providers.test_lost_requests import ANSWER, Service, anthropic_over, error_event, message_stream
from tests.providers.test_subscription_choice import SequentialRunner, provider_for
from tests.support.providers_fakes import FakeProcess

CHAT_ANSWER = 'data: {"choices":[{"delta":{"content":"done\\n"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
LIMITED_IN_STREAM = 'data: {"error":{"code":429,"message":"busy"}}\n\n'
USED_UP = {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota",
                     "code": "insufficient_quota"}}

__all__ = ["anthropic_over"]


def dispatch_over(brain: Brain, folder: Path, backup: Callable[[], Brain] | None = None) -> VisualDispatch:
    path = folder / "usage.sqlite3"
    dispatch = VisualDispatch(brain, Controls(Policy(), Allowance(path), Measurement(Store(path)), lambda: True, backup))
    dispatch.resend_pauses = (0.0, 0.0)

    return dispatch


def chat_brain(respond: Callable[[httpx.Request], httpx.Response]) -> ChatBrain:
    brain = ChatBrain("openrouter", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))

    return brain


def verbs(dispatch: Dispatch) -> list[str]:
    return [action.verb for action in dispatch.plan("en", "run", None, [])]


@pytest.mark.parametrize("limited", [429, LIMITED_IN_STREAM], ids=["status", "in_stream"])
def test_a_request_the_service_limits_for_a_moment_is_sent_again(tmp_path: Path, limited: int | str) -> None:
    service = Service(limited, CHAT_ANSWER)

    assert verbs(dispatch_over(chat_brain(service), tmp_path)) == ["done"]
    assert service.calls == 2


@pytest.mark.parametrize("limited", [429, message_stream(error_event("rate_limit_error"))], ids=["status", "in_stream"])
def test_a_limited_anthropic_request_is_sent_again(
    anthropic_over: Callable[[Service], VisualDispatch], limited: int | str,
) -> None:
    service = Service(limited, ANSWER)

    assert verbs(anthropic_over(service)) == ["done"]
    assert service.calls == 2


def test_a_request_that_stays_limited_is_given_up_as_limited(tmp_path: Path) -> None:
    service = Service(429, 429, 429)

    with pytest.raises(BrainError) as failure:
        verbs(dispatch_over(chat_brain(service), tmp_path))

    assert failure.value.status_code == 429
    assert service.calls == 3


def test_a_limited_request_goes_to_the_backup_without_waiting(tmp_path: Path) -> None:
    primary, backup = Service(429), Service(CHAT_ANSWER)

    assert verbs(dispatch_over(chat_brain(primary), tmp_path, lambda: chat_brain(backup))) == ["done"]
    assert (primary.calls, backup.calls) == (1, 1)


def test_a_quota_that_ran_out_is_no_credit_and_is_not_sent_again(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(429, json=USED_UP)

    with pytest.raises(BrainError) as failure:
        verbs(dispatch_over(chat_brain(respond), tmp_path))

    assert failure.value.status_code == 402
    assert len(calls) == 1


def test_a_subscription_that_reached_its_limit_is_not_run_again(tmp_path: Path) -> None:
    failed = json.dumps({"type": "turn.failed", "error": {"code": "usage_limit_reached"}})
    runner = SequentialRunner([FakeProcess(lines=[failed]), FakeProcess(lines=[failed])])

    with pytest.raises(BrainError) as failure:
        path = tmp_path / "usage.sqlite3"
        controls = Controls(Policy(), Allowance(path), Measurement(Store(path)), lambda: True)
        verbs(Dispatch(provider_for("chatgpt", runner, tmp_path).brain(), controls))

    assert failure.value.status_code == 429
    assert len(runner.calls) == 1
