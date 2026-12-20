from __future__ import annotations

import json

import httpx
import pytest

from runtime.judge.client import ChatEndpoint, chat_completer
from runtime.judge.schema import JudgeError

BASE_URL = "https://example.test/v1"
MESSAGES = [{"role": "system", "content": "answer"}]
LONG_MESSAGE = 5000


def _client(handler: object) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _endpoint(provider: str = "groq", model: str = "fast-model") -> ChatEndpoint:
    return ChatEndpoint(provider=provider, base_url=BASE_URL, model=model, api_key="secret")


def _answer_handler(captured: list[httpx.Request], content: str) -> object:
    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": content},
                                                     "finish_reason": "stop"}]})

    return respond


def test_the_request_is_a_non_streaming_json_object_completion() -> None:
    captured: list[httpx.Request] = []
    complete = chat_completer(_endpoint(), _client(_answer_handler(captured, "{}")))

    reply = complete(MESSAGES, 120, 3.0)

    assert reply == "{}"
    request = captured[0]
    assert request.url == "https://example.test/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer secret"
    body = json.loads(request.content)
    assert body["model"] == "fast-model"
    assert body["max_tokens"] == 120
    assert body["stream"] is False
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"] == MESSAGES


def test_a_trailing_slash_on_the_base_url_is_ignored() -> None:
    captured: list[httpx.Request] = []
    endpoint = ChatEndpoint(provider="groq", base_url=BASE_URL + "/", model="fast-model")
    complete = chat_completer(endpoint, _client(_answer_handler(captured, "{}")))

    complete(MESSAGES, 10, 1.0)

    assert captured[0].url.path == "/v1/chat/completions"
    assert "authorization" not in [name.lower() for name in captured[0].headers]


def test_a_refused_request_raises_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="no")

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)


def test_a_refused_request_carries_the_vendor_short_reason() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "unsupported parameter"}})

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError) as raised:
        complete(MESSAGES, 10, 1.0)

    assert "HTTP 400" in str(raised.value)
    assert "unsupported parameter" in str(raised.value)


def test_a_long_vendor_reason_is_cut_before_it_is_kept() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "x" * LONG_MESSAGE}})

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError) as raised:
        complete(MESSAGES, 10, 1.0)

    assert len(str(raised.value)) < 300


def test_a_reply_cut_at_the_token_limit_raises_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"task_done": 0.'},
                                                     "finish_reason": "length"}]})

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError) as raised:
        complete(MESSAGES, 10, 1.0)

    assert "cut" in str(raised.value)


@pytest.mark.parametrize("payload", [{}, {"choices": []}, {"choices": [{"message": {"content": ""}}]}])
def test_a_reply_without_content_raises_a_judge_error(payload: dict) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)


def test_an_unreachable_endpoint_raises_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)


def test_a_body_that_is_not_json_raises_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    complete = chat_completer(_endpoint(), _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)
