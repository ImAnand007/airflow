from __future__ import annotations

import httpx
import pytest

from runtime import model_options
from runtime.planner import ChatBrain

from tests.support.gbnf import compiled
from tests.support.template_server import TemplateServer, does_not_know_templates, with_channels

PICTURE = "data:image/jpeg;base64,AAAA"
PRIVATE_REQUEST = "press the row of the private patient"
LOOK_LINE = "\nlook  get a fresh picture"
NO_PICTURES = {"error": {"code": 500, "message": "image input is not supported - hint: provide the mmproj"}}


@pytest.fixture(autouse=True)
def looking_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")


def a_brain(server: TemplateServer, provider: str = "local", model: str = "any") -> ChatBrain:
    brain = ChatBrain(provider, model=model, api_key="fake")
    brain.http.close()
    brain.http = server.client()
    brain.log_usage = False

    return brain


def planned(brain: ChatBrain, picture: str | None = None) -> list[str]:
    try:
        return [action.line() for action in brain.plan("en", PRIVATE_REQUEST, None, [], picture=picture)]
    finally:
        brain.http.close()


def instructions(chat: dict[str, object]) -> str:
    return chat["messages"][0]["content"]


def test_a_local_server_is_asked_for_action_lines_and_nothing_else() -> None:
    server = TemplateServer(with_channels)

    assert planned(a_brain(server)) == ["done"]

    grammar = compiled(server.chats[0]["grammar"])
    assert grammar.fullmatch("<|model|><|text|>press #2\ndone")
    assert not grammar.fullmatch('<|model|>press<|call|>{"id": 2}')


def test_the_template_is_asked_for_without_anything_of_the_request() -> None:
    server = TemplateServer(with_channels)

    planned(a_brain(server))

    assert len(server.templates) == 3
    assert PRIVATE_REQUEST not in str(server.templates)


@pytest.mark.parametrize("provider", ["ollama", "lmstudio", "vllm", "openrouter", "gemini"])
def test_any_other_server_is_asked_as_before(provider: str) -> None:
    server = TemplateServer(with_channels)

    planned(a_brain(server, provider))

    assert server.templates == []
    assert "grammar" not in server.chats[0]


def test_a_server_that_does_not_know_its_template_gets_the_request_without_a_grammar() -> None:
    server = TemplateServer(with_channels)
    brain = a_brain(server)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(
        lambda request: does_not_know_templates(request) or server.respond(request)))

    assert planned(brain) == ["done"]
    assert "grammar" not in server.chats[0]


def test_a_model_that_reads_no_pictures_is_not_told_to_look_and_cannot() -> None:
    server = TemplateServer(with_channels, [httpx.Response(500, json=NO_PICTURES)])

    assert planned(a_brain(server, model="blind"), PICTURE) == ["done"]

    seeing, blind = server.chats
    assert LOOK_LINE in instructions(seeing) and LOOK_LINE not in instructions(blind)
    assert compiled(seeing["grammar"]).fullmatch("<|model|><|text|>look")
    assert not compiled(blind["grammar"]).fullmatch("<|model|><|text|>look")


def test_a_local_model_is_not_told_to_look_while_looking_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    server = TemplateServer(with_channels)

    planned(a_brain(server))

    assert "look first" not in instructions(server.chats[0])
    assert not compiled(server.chats[0]["grammar"]).fullmatch("<|model|><|text|>look")


def test_a_cloud_model_that_reads_no_pictures_keeps_its_instructions() -> None:
    server = TemplateServer(with_channels)
    model_options.remember_text_only("openrouter", "example/blind")

    planned(a_brain(server, "openrouter", "example/blind"))

    assert LOOK_LINE in instructions(server.chats[0])
