from __future__ import annotations

import json
from types import SimpleNamespace

import httpx

from runtime.intelligence.catalog import FAST
from runtime.intelligence.policy import Policy, tier_model
from runtime.judge import questions
from runtime.judge.chain import FallbackJudge
from runtime.judge.factory import build
from runtime.judge.local import LocalJudge
from runtime.judge.schema import Evidence
from runtime.judge.settings import JudgeSettings
from runtime.judge.structured import StructuredJudge
from runtime.planner import ChatBrain
from runtime.providers.anthropic import AnthropicBrain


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


def test_a_vendor_model_spec_builds_a_judge_for_that_vendor() -> None:
    captured: list[httpx.Request] = []
    client = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.8}))))

    judge = build(JudgeSettings(model="groq:fast-judge"), _brain(), http=client,
                  key_lookup=lambda name: "fake")
    answer = judge.decide([questions.task_done()], Evidence(text="done"), 1.0)[0]

    assert answer.probability == 0.8 and answer.backend == "groq"
    assert str(captured[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert json.loads(captured[0].content)["model"] == "fast-judge"


def test_a_vendor_model_spec_without_a_stored_key_stays_local() -> None:
    judge = build(JudgeSettings(model="groq:fast-judge"), _brain(), key_lookup=lambda name: None)

    assert isinstance(judge, LocalJudge)


def test_the_native_claude_brain_builds_a_messages_judge() -> None:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(
            {"task_done": 0.9})}], "stop_reason": "end_turn"})

    brain = AnthropicBrain(api_key="fake", http=httpx.Client(transport=httpx.MockTransport(respond)))
    brain.log_usage = False
    judge = build(JudgeSettings(), brain)

    answer = judge.decide([questions.task_done()], Evidence(text="done"), 1.0)[0]

    assert answer.probability == 0.9 and answer.backend == "anthropic"
    assert str(captured[0].url) == "https://api.anthropic.com/v1/messages"


def _routed(brain: object, account: str = "key") -> SimpleNamespace:
    return SimpleNamespace(primary=brain, controls=SimpleNamespace(policy=Policy(primary=account)))


def test_a_routed_planner_is_judged_through_its_primary_brain() -> None:
    brain = _brain()
    captured: list[httpx.Request] = []
    brain.http = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.8}))))

    answer = build(JudgeSettings(), _routed(brain)).decide([questions.task_done()], Evidence(text="done"), 1.0)[0]

    assert answer.probability == 0.8 and answer.backend == "openrouter"


def test_a_routed_planner_is_judged_by_the_fast_model_of_its_account() -> None:
    brain = _brain()
    brain.model = "slow/model"
    captured: list[httpx.Request] = []
    brain.http = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.5}))))

    build(JudgeSettings(), _routed(brain)).decide([questions.task_done()], Evidence(), 1.0)

    assert json.loads(captured[0].content)["model"] == tier_model("key", FAST) != "slow/model"


def test_a_routed_planner_keeps_the_configured_judge_model() -> None:
    brain = _brain()
    captured: list[httpx.Request] = []
    brain.http = httpx.Client(transport=httpx.MockTransport(_reply(captured, json.dumps({"task_done": 0.5}))))

    build(JudgeSettings(model="custom/model"), _routed(brain)).decide([questions.task_done()], Evidence(), 1.0)

    assert json.loads(captured[0].content)["model"] == "custom/model"


def test_a_routed_private_planner_stays_local() -> None:
    brain = _brain()
    brain.sees_content = False

    assert isinstance(build(JudgeSettings(), _routed(brain)), LocalJudge)


def test_a_routed_planner_with_no_chat_brain_stays_local() -> None:
    assert isinstance(build(JudgeSettings(), _routed(object())), LocalJudge)
