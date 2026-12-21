from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from runtime import preferences
from runtime.intelligence.policy import Policy
from runtime.judge.enums import QuestionKind
from runtime.judge.schema import Evidence, Question
from runtime.planner import ChatBrain
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _judge
from tests.realtime.scene import Scene
from tests.realtime.test_agent import tool_call


@pytest.fixture(autouse=True)
def clear_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def test_check_uses_the_routed_cloud_judges_answer() -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"screen": 0.1})}}]})

    brain = ChatBrain("openrouter", model="slow/model", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    planner = SimpleNamespace(primary=brain, controls=SimpleNamespace(policy=Policy(primary="key")))
    parts = SimpleNamespace(live=SimpleNamespace(session=SimpleNamespace(brain=object()),
                                                  cloud=SimpleNamespace(brain=planner)))
    scene = Scene([tool_call("check", {"question": "Is the field empty?"})])
    agent = LiveAgent(scene.backend, replace(scene.deps(), judge=_judge(parts)))

    agent.step(0.0)

    assert scene.backend.answers == [("c1", "no")]
    assert json.loads(requests[0].content)["model"] != "slow/model"


def test_check_uses_the_local_judge_when_the_cloud_planner_is_revoked() -> None:
    parts = SimpleNamespace(live=SimpleNamespace(session=SimpleNamespace(brain=object()), cloud=None))
    question = Question(name="screen", kind=QuestionKind.PREDICATE, instructions="Is it empty?")

    answers = _judge(parts).decide([question], Evidence(text="screen"), 1.0)

    assert answers[0].backend == "local"
    assert answers[0].probability == 0.5


def test_check_refreshes_planner_consent_before_building_a_judge() -> None:
    live = SimpleNamespace(session=SimpleNamespace(brain=object()), cloud=SimpleNamespace(brain=object()))
    live.refresh_planner = lambda: setattr(live, "cloud", None)
    parts = SimpleNamespace(live=live)
    question = Question(name="screen", kind=QuestionKind.PREDICATE, instructions="Is it empty?")

    answers = _judge(parts).decide([question], Evidence(text="screen"), 1.0)

    assert answers[0].backend == "local"
    assert live.cloud is None
