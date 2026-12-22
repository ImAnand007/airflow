from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError, Unreadable
from runtime.intelligence.dispatch import VisualDispatch
from runtime.lang import document
from runtime.planner import ChatBrain
from runtime.providers.anthropic import AnthropicBrain
from tests.planning.test_plannerfailure import Failing
from tests.providers.test_lost_requests import ANSWER, Service, error_event, message_stream, text_event
from tests.providers.test_ratelimits import CHAT_ANSWER, dispatch_over, verbs
from tests.support.longtask_fakes import BoardSession

PAGE = "<!DOCTYPE html>\n<html><body>Sign in to this network</body></html>\n"
DAMAGED = 'data: {"choices":[{"delta":\n\ndata: }}\n\n'
CLOSED = ": keep-alive\n\n"
CLOSED_AFTER_HALF_A_LINE = 'data: {"choices":[{"delta":{"content":"pre"}}]}\n\n'
UNREADABLE = {"page": PAGE, "damaged": DAMAGED, "closed": CLOSED, "empty": "", "half": CLOSED_AFTER_HALF_A_LINE,
              "no_event": "data: []\n\n"}
NATIVE_UNREADABLE = {"page": PAGE, "damaged": "data: not json\n\n", "closed": CLOSED, "empty": "",
                     "half": message_stream(text_event("pre"))}


def chat_event(text: str, reason: str | None = None) -> str:
    return "data: " + json.dumps({"choices": [{"delta": {"content": text}, "finish_reason": reason}]}) + "\n\n"


@pytest.fixture
def over(tmp_path: Path) -> Iterator[Callable[..., VisualDispatch]]:
    clients: list[httpx.Client] = []

    def build(service: Service, is_native: bool = False) -> VisualDispatch:
        clients.append(httpx.Client(transport=httpx.MockTransport(service)))
        if is_native:
            brain = AnthropicBrain(api_key="fake", http=clients[-1])
        else:
            brain = ChatBrain("openrouter", api_key="fake")
            brain.http.close()
            brain.http = clients[-1]
        dispatch = dispatch_over(brain, tmp_path)
        dispatch.resend_pauses = (0.0,) * 5

        return dispatch

    yield build

    for client in clients:
        client.close()


@pytest.mark.parametrize("reply", UNREADABLE.values(), ids=UNREADABLE)
def test_a_chat_reply_that_cannot_be_read_is_asked_for_once_more(over: Callable, reply: str) -> None:
    service = Service(reply, CHAT_ANSWER)

    assert verbs(over(service)) == ["done"]
    assert service.calls == 2


@pytest.mark.parametrize("reply", NATIVE_UNREADABLE.values(), ids=NATIVE_UNREADABLE)
def test_an_anthropic_reply_that_cannot_be_read_is_asked_for_once_more(over: Callable, reply: str) -> None:
    service = Service(reply, ANSWER)

    assert verbs(over(service, is_native=True)) == ["done"]
    assert service.calls == 2


@pytest.mark.parametrize("is_native", [False, True])
@pytest.mark.parametrize("lang", ["es", "en"])
def test_a_second_reply_that_cannot_be_read_ends_the_task_in_the_persons_language(
    over: Callable, is_native: bool, lang: str,
) -> None:
    service = Service(PAGE, PAGE, PAGE)

    with pytest.raises(Unreadable) as raised:
        verbs(over(service, is_native=is_native))
    report = BoardSession(Failing(raised.value)).handle("play a game", lang)

    assert service.calls == 2
    assert report.error == report.answer == document(lang)["answers"]["unanswered"]


def test_a_lost_connection_after_an_unreadable_reply_is_still_waited_out(over: Callable) -> None:
    service = Service(PAGE, httpx.ConnectError("lost"), httpx.ConnectError("lost"), CHAT_ANSWER)

    assert verbs(over(service)) == ["done"]
    assert service.calls == 4


def test_a_stream_damaged_after_an_action_is_never_replayed(over: Callable) -> None:
    service = Service(chat_event("wait\n") + DAMAGED, CHAT_ANSWER)
    stream = over(service).plan("en", "run", None, [])

    assert next(stream).verb == "wait"
    with pytest.raises(BrainError):
        next(stream)
    assert service.calls == 1


@pytest.mark.parametrize("reply", [
    chat_event("", "content_filter"), 'data: {"error":{"message":"no such option","type":"invalid_request_error"}}\n\n',
], ids=["filtered", "refused_in_stream"])
def test_a_reply_the_vendor_ended_itself_is_not_asked_for_again(over: Callable, reply: str) -> None:
    service = Service(reply, CHAT_ANSWER)

    with pytest.raises(BrainError) as raised:
        verbs(over(service))
    assert not raised.value.is_passing
    assert service.calls == 1


@pytest.mark.parametrize("reply", [
    message_stream({"type": "message_delta", "delta": {"stop_reason": "max_tokens"}}),
    message_stream({"type": "message_delta", "delta": {"stop_reason": "refusal"}}),
    message_stream(error_event("invalid_request_error")),
], ids=["no_room", "refusal", "refused_in_stream"])
def test_an_anthropic_reply_the_vendor_ended_itself_is_not_asked_for_again(over: Callable, reply: str) -> None:
    service = Service(reply, ANSWER)

    with pytest.raises(BrainError) as raised:
        verbs(over(service, is_native=True))
    assert not raised.value.is_passing
    assert service.calls == 1


def test_a_whole_reply_with_nothing_to_do_is_not_asked_for_again(over: Callable) -> None:
    service = Service("data: [DONE]\n\n", CHAT_ANSWER)

    assert verbs(over(service)) == []
    assert service.calls == 1
