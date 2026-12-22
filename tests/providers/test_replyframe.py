from __future__ import annotations

import httpx
import pytest

from runtime.linegrammar import ReplyFrame
from runtime.replyframe import read_frame

from tests.support.template_server import Render, TemplateServer, with_channels, with_tags, without_thought

BASE_URL = "http://127.0.0.1:8177/v1"


@pytest.mark.parametrize(("render", "frame"), [
    (with_channels, ReplyFrame("<|model|><|text|>", "<|model|><|thought|>", "<|end|><|model|><|text|>")),
    (with_tags, ReplyFrame("\n\n</thought>\n\n", "\n", "\n</thought>\n\n")),
    (without_thought, ReplyFrame()),
])
def test_the_template_of_the_model_says_what_it_writes_around_an_answer(render: Render, frame: ReplyFrame) -> None:
    with TemplateServer(render).client() as http:
        assert read_frame(http, BASE_URL) == frame


def test_a_template_that_rewrites_the_prompt_for_an_answer_tells_nothing() -> None:
    def rewriting(messages: list[dict[str, str]]) -> str:
        return f"{len(messages)} messages: " + "".join(message["content"] for message in messages)

    with TemplateServer(rewriting).client() as http:
        assert read_frame(http, BASE_URL) is None


@pytest.mark.parametrize("answer", [
    httpx.Response(404), httpx.Response(503, json={"error": "loading"}), httpx.Response(200, text="<html>"),
    httpx.Response(200, json=[]), httpx.Response(200, json={"prompt": None}),
])
def test_a_server_that_does_not_tell_its_template_gives_no_frame(answer: httpx.Response) -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda _: answer)) as http:
        assert read_frame(http, BASE_URL) is None


def test_a_server_that_does_not_answer_gives_no_frame() -> None:
    def silent(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("silent", request=request)

    with httpx.Client(transport=httpx.MockTransport(silent)) as http:
        assert read_frame(http, BASE_URL) is None
