from __future__ import annotations

import json

import httpx
import pytest

from runtime.judge.messages import messages_completer
from runtime.judge.schema import JudgeError

BASE_URL = "https://api.anthropic.com"
MESSAGES = [{"role": "system", "content": "answer"}, {"role": "user", "content": "evidence"}]
PICTURE = "data:image/jpeg;base64,QUJD"


def _client(handler: object) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _answer(captured: list[httpx.Request], text: str) -> object:
    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}],
                                         "stop_reason": "end_turn"})

    return respond


def test_the_request_posts_to_messages_without_streaming_or_sampling() -> None:
    captured: list[httpx.Request] = []
    complete = messages_completer(BASE_URL, "secret", "claude-haiku-5-5", _client(_answer(captured, "{}")))

    reply = complete(MESSAGES, 200, 3.0)

    assert reply == "{}"
    request = captured[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "secret"
    assert request.headers["anthropic-version"] == "2026-10-21"
    body = json.loads(request.content)
    assert body["model"] == "claude-haiku-5-5"
    assert body["max_tokens"] == 8000
    assert body["output_config"] == {"effort": "low"}
    assert body["system"] == [{"type": "text", "text": "answer",
                               "cache_control": {"type": "ephemeral"}}]
    assert body["messages"] == [{"role": "user", "content": "evidence"}]
    sent = request.content.decode()
    for name in ("temperature", "top_p", "top_k", "thinking", "stream"):
        assert name not in sent


def test_a_picture_block_becomes_an_anthropic_image_block() -> None:
    captured: list[httpx.Request] = []
    complete = messages_completer(BASE_URL, "secret", "model", _client(_answer(captured, "{}")))
    messages = [MESSAGES[0], {"role": "user", "content": [
        {"type": "text", "text": "look"},
        {"type": "image_url", "image_url": {"url": PICTURE}}]}]

    complete(messages, 10, 1.0)

    content = json.loads(captured[0].content)["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "look"}
    assert content[1] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                      "data": "QUJD"}}


def test_a_refusal_is_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"content": [], "stop_reason": "refusal"})

    complete = messages_completer(BASE_URL, "secret", "model", _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)


def test_a_refused_request_is_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="no")

    complete = messages_completer(BASE_URL, "secret", "model", _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)


def test_a_reply_cut_at_the_token_limit_is_a_judge_error() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"content": [{"type": "text", "text": '{"task_done": 0.'}],
                                         "stop_reason": "max_tokens"})

    complete = messages_completer(BASE_URL, "secret", "model", _client(respond))

    with pytest.raises(JudgeError) as raised:
        complete(MESSAGES, 10, 1.0)

    assert "cut" in str(raised.value)


@pytest.mark.parametrize("payload", [{}, {"content": []}, {"content": [{"type": "text", "text": ""}]}])
def test_a_reply_without_text_is_a_judge_error(payload: dict) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    complete = messages_completer(BASE_URL, "secret", "model", _client(respond))

    with pytest.raises(JudgeError):
        complete(MESSAGES, 10, 1.0)
