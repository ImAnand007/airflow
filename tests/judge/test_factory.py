from __future__ import annotations

import json

import httpx

from runtime.judge import questions
from runtime.judge.chain import FallbackJudge
from runtime.judge.factory import build
from runtime.judge.local import LocalJudge
from runtime.judge.schema import Evidence
from runtime.judge.settings import JudgeSettings
from runtime.judge.structured import StructuredJudge
from runtime.planner import ChatBrain


def _brain() -> ChatBrain:
    brain = ChatBrain("openrouter", api_key="fake")
    brain.http.close()

    return brain


def _reply(captured: list[httpx.Request], content: str) -> object:
    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return respond


def test_no_chat_brain_gets_the_local_judge() -> None:
    assert isinstance(build(JudgeSettings(), None), LocalJudge)


def test_a_planner_that_is_not_a_chat_brain_gets_the_local_judge() -> None:
    assert isinstance(build(JudgeSettings(), object()), LocalJudge)


def test_a_private_chat_brain_gets_the_local_judge() -> None:
    brain = _brain()
    brain.sees_content = False

    assert isinstance(build(JudgeSettings(), brain), LocalJudge)


def test_a_disabled_judge_stays_local() -> None:
    assert isinstance(build(JudgeSettings(enabled=False), _brain()), LocalJudge)


def test_a_chat_brain_is_wrapped_in_a_fallback_chain() -> None:
    judge = build(JudgeSettings(), _brain())

    assert isinstance(judge, FallbackJudge)
    assert isinstance(judge.primary, StructuredJudge)
    assert judge.primary.name == "openrouter"


def test_the_model_judge_reuses_the_brain_endpoint() -> None:
    brain = _brain()
    captured: list[httpx.Request] = []
    brain.http = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.9}))))

    answer = build(JudgeSettings(), brain).decide([questions.task_done()], Evidence(text="done"), 1.0)[0]

    assert answer.probability == 0.9
    assert answer.backend == "openrouter"
    assert captured[0].url.path.endswith("/chat/completions")


def test_the_configured_model_overrides_the_brain_model() -> None:
    brain = _brain()
    captured: list[httpx.Request] = []
    brain.http = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.5}))))

    build(JudgeSettings(model="custom/model"), brain).decide([questions.task_done()], Evidence(), 1.0)

    assert json.loads(captured[0].content)["model"] == "custom/model"
