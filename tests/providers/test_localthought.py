from __future__ import annotations

import httpx
import pytest

from runtime.errors import BrainError
from runtime.model_options import MAX_TOKENS_WITH_REASONING, ReasoningMemory, supports_picture
from runtime.planner import ChatBrain
from runtime.providers import reading

from tests.support.template_server import TemplateServer, streamed, with_channels

PICTURE = "data:image/jpeg;base64,AAAA"
NO_EFFORT = {"reasoning_effort": "none"}
NO_THINKING = {"chat_template_kwargs": {"enable_thinking": False}}
TOO_LONG = "the request exceeds the available context size (4096 tokens), try increasing it"
WITHOUT_A_THOUGHT = [
    ("local", NO_EFFORT | NO_THINKING), ("ollama", NO_EFFORT),
    ("lmstudio", NO_EFFORT | NO_THINKING), ("vllm", NO_THINKING),
]


def a_brain(server: TemplateServer, provider: str = "ollama", model: str = "any") -> ChatBrain:
    brain = ChatBrain(provider, model=model, api_key="fake")
    brain.http.close()
    brain.http = server.client()
    brain.log_usage = False
    brain.reasoning_memory = ReasoningMemory()

    return brain


def planned(brain: ChatBrain, picture: str | None = None) -> list[str]:
    return [action.line() for action in brain.plan("en", "press it", None, [], picture=picture)]


def told(body: dict[str, object]) -> dict[str, object]:
    return {name: body[name] for name in ("reasoning_effort", "chat_template_kwargs") if name in body}


@pytest.mark.parametrize(("provider", "fields"), WITHOUT_A_THOUGHT)
def test_a_server_on_this_mac_is_told_to_answer_without_a_thought(provider: str, fields: dict[str, object]) -> None:
    server = TemplateServer(with_channels)

    planned(a_brain(server, provider))

    assert told(server.chats[0]) == fields


@pytest.mark.parametrize("provider", ["local", "ollama", "lmstudio", "vllm"])
def test_a_turn_with_something_to_work_out_may_think_and_has_the_room(provider: str) -> None:
    server = TemplateServer(with_channels)
    brain = a_brain(server, provider)
    brain.limited_reasoning = True

    planned(brain)

    assert told(server.chats[0]) == {}
    assert server.chats[0]["max_tokens"] == MAX_TOKENS_WITH_REASONING


@pytest.mark.parametrize("provider", ["openrouter", "gemini", "openai"])
def test_a_cloud_account_is_not_sent_the_fields_of_a_server_on_this_mac(provider: str) -> None:
    server = TemplateServer(with_channels)

    planned(a_brain(server, provider))

    assert told(server.chats[0]) == {}


def test_a_server_that_cannot_turn_the_thought_off_is_asked_again_and_remembered() -> None:
    refusal = httpx.Response(400, json={"error": {"message": "reasoning cannot be disabled for this model"}})
    server = TemplateServer(with_channels, [refusal, streamed("done\n"), streamed("done\n")])
    brain = a_brain(server)

    assert planned(brain, PICTURE) == ["done"]
    planned(brain)

    assert [told(body) for body in server.chats] == [NO_EFFORT, {}, {}]
    assert isinstance(server.chats[1]["messages"][-1]["content"], list)


def test_the_template_is_read_as_the_request_will_use_it() -> None:
    asked: list[bytes] = []
    server = TemplateServer(with_channels)
    brain = a_brain(server, "local")
    brain.http = httpx.Client(transport=httpx.MockTransport(
        lambda request: asked.append(request.content) or server.respond(request)))

    planned(brain)

    assert len(server.templates) == 3
    assert all(b'"enable_thinking":false' in content for content in asked[:3])


@pytest.mark.parametrize(("status", "error"), [
    (404, "Only 'text' content type is supported."),
    (500, {"message": "image input is not supported - hint: provide the mmproj"}),
    (400, {"message": "Model does not support images."}),
])
def test_a_model_that_reads_no_pictures_is_not_sent_another(status: int, error: object) -> None:
    server = TemplateServer(with_channels, [httpx.Response(status, json={"error": error}), streamed("done\n")])
    brain = a_brain(server, "vllm", f"blind-{status}")

    assert planned(brain, PICTURE) == ["done"]
    assert not supports_picture("vllm", f"blind-{status}")


def test_a_request_too_long_with_its_picture_does_not_make_the_model_blind() -> None:
    refusal = httpx.Response(400, json={"error": {"message": TOO_LONG}})
    server = TemplateServer(with_channels, [refusal, streamed("done\n")])
    brain = a_brain(server, "lmstudio", "short-context")

    assert planned(brain, PICTURE) == ["done"]
    assert isinstance(server.chats[1]["messages"][-1]["content"], str)
    assert supports_picture("lmstudio", "short-context")


def test_a_request_too_long_even_without_its_picture_says_why() -> None:
    server = TemplateServer(with_channels, [httpx.Response(400, json={"error": {"message": TOO_LONG}}) for _ in "12"])

    with pytest.raises(BrainError, match="available context size"):
        planned(a_brain(server, "lmstudio", "tiny-context"), PICTURE)


@pytest.mark.parametrize("fields", ["none", {"stop": ["done"]}])
def test_an_unknown_way_to_answer_without_a_thought_is_refused(fields: object) -> None:
    entry = {"base_url": "http://127.0.0.1:1/v1", "key_env": None, "cloud": False, "default_model": "", "wire": "chat",
             "models_path": "/models", "vision": "unknown", "without_thought": fields}

    with pytest.raises(ValueError, match="without a thought"):
        reading.parse({"providers": {"example": entry}, "quirks": {}})
