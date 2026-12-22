from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import CONNECT_TIMEOUT_IN_SECONDS
from runtime.providers import registry
from runtime.providers.anthropic import AnthropicBrain
from runtime.providers.custom import CustomEndpoint
from runtime.providers.generic import ChatProvider
from runtime.providers.schema import Vendor
from tests.providers.test_subscription_choice import CLAUDE_EVENTS, SequentialRunner, provider_for
from tests.support.providers_fakes import FakeProcess

FIRST_SCREEN_IN_SECONDS = 31.0     # measured: 2,288 tokens read by a model of 30B parameters
LOCAL_VENDORS = tuple(vendor for vendor in registry.vendors() if vendor.is_local)
CLOUD_VENDORS = tuple(vendor for vendor in registry.vendors() if vendor.cloud)
CUSTOM = CustomEndpoint("https://compatible.example/v1", "compatible-model")

Respond = Callable[[httpx.Request], httpx.Response]
Build = Callable[[Respond], VisualDispatch]


def message_stream(*events: dict[str, object]) -> str:
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)


def text_event(text: str) -> dict[str, object]:
    return {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}


def error_event(kind: str) -> dict[str, object]:
    return {"type": "error", "error": {"type": kind}}


ANSWER = message_stream(text_event("done\n"), {"type": "message_delta", "delta": {"stop_reason": "end_turn"}})


class Service:
    def __init__(self, *outcomes: Exception | int | str) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome)

        return httpx.Response(200, text=outcome)


@pytest.fixture
def anthropic_over(tmp_path: Path) -> Iterator[Build]:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    clients: list[httpx.Client] = []

    def build(respond: Respond) -> VisualDispatch:
        clients.append(httpx.Client(transport=httpx.MockTransport(respond)))
        brain = AnthropicBrain(api_key="fake", http=clients[-1])
        dispatch = VisualDispatch(brain, Controls(Policy(), Allowance(path), measurement, lambda: True))
        dispatch.resend_pauses = (0.0, 0.0)

        return dispatch

    yield build

    measurement.close()
    for client in clients:
        client.close()


@pytest.mark.parametrize("vendor", CLOUD_VENDORS, ids=lambda vendor: vendor.name)
def test_every_cloud_account_gives_up_a_connection_that_hangs_in_seconds(vendor: Vendor) -> None:
    endpoint = CUSTOM if vendor.reads_endpoint_from_settings else None
    brain = ChatProvider(vendor, model="test-model", api_key="fake", endpoint=endpoint).brain()
    try:
        timeout = brain.http.timeout
    finally:
        brain.http.close()

    assert timeout.connect == CONNECT_TIMEOUT_IN_SECONDS
    assert timeout.read == (vendor.silence_in_seconds or 30.0)


@pytest.mark.parametrize("vendor", LOCAL_VENDORS, ids=lambda vendor: vendor.name)
def test_a_server_on_this_mac_has_time_to_read_the_first_screen(vendor: Vendor) -> None:
    brain = ChatProvider(vendor, model="test-model").brain()
    try:
        timeout = brain.http.timeout
    finally:
        brain.http.close()

    assert timeout.read > 2 * FIRST_SCREEN_IN_SECONDS


def test_the_anthropic_stream_is_lost_before_the_whole_request_times_out() -> None:
    silence = registry.vendor_for("anthropic").silence_in_seconds

    assert silence is not None and silence < 30.0


@pytest.mark.parametrize("failure", [
    httpx.ConnectTimeout("hung"), httpx.ConnectError("lost"), httpx.ReadTimeout("silent"), 503, 529,
    message_stream(error_event("overloaded_error")), message_stream(error_event("api_error")),
    message_stream(error_event("timeout_error")),
], ids=["hung", "lost", "silent", "unavailable", "overloaded", "overloaded_in_stream", "failed_in_stream",
        "late_in_stream"])
def test_an_anthropic_request_that_was_lost_is_sent_again(
    anthropic_over: Build, failure: Exception | int | str,
) -> None:
    service = Service(failure, ANSWER)

    assert [action.verb for action in anthropic_over(service).plan("en", "run", None, [])] == ["done"]
    assert service.calls == 2


@pytest.mark.parametrize("failure", [400, 401, 404, message_stream(error_event("invalid_request_error"))])
def test_an_anthropic_request_that_was_refused_is_not_sent_again(
    anthropic_over: Build, failure: int | str,
) -> None:
    service = Service(failure, ANSWER)

    with pytest.raises(BrainError):
        list(anthropic_over(service).plan("en", "run", None, []))
    assert service.calls == 1


def test_an_anthropic_reply_that_failed_after_an_action_is_never_replayed(anthropic_over: Build) -> None:
    service = Service(message_stream(text_event("wait\n"), error_event("overloaded_error")), ANSWER)
    stream = anthropic_over(service).plan("en", "run", None, [])

    assert next(stream).verb == "wait"
    with pytest.raises(BrainError):
        next(stream)
    assert service.calls == 1


def test_an_overload_the_claude_program_reports_is_answered_by_another_run(tmp_path: Path) -> None:
    overload = json.dumps({"type": "stream_event", "event": error_event("overloaded_error")})
    runner = SequentialRunner([FakeProcess(lines=[overload]), FakeProcess(lines=CLAUDE_EVENTS)])
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    brain = provider_for("claude", runner, tmp_path).brain()
    dispatch = Dispatch(brain, Controls(Policy(), Allowance(path), measurement, lambda: True))

    assert [action.verb for action in dispatch.plan("en", "run", None, [])] == ["done"]
    measurement.close()
    assert len(runner.calls) == 2
