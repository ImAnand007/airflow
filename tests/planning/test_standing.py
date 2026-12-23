from __future__ import annotations

import json

import httpx
import pytest

from runtime.planner import PROVIDERS, ChatBrain, system_prompt
from runtime.snapshot import Element, Snapshot
from runtime.standing import StandingNote

SOL = "openai/gpt-6.2-sol"
PICTURE = "data:image/jpeg;base64,AAAA"
SKILLS = StandingNote('Learned skills:\nrun "open new tab"  opens an empty tab')
CACHED = {"type": "ephemeral"}


class Vault:
    def names(self) -> list[str]:
        return ["me.city"]

    def hide(self, text: str) -> str:
        return text.replace("Rosario", "{me.city}")


def _screen(label: str) -> Snapshot:
    return Snapshot(app={"name": "Board", "pid": 3}, window="Board",
                    elements=[Element(1, "AXButton", "button", label, handle="move")])


def _contents(model: str, turns: list[tuple[str, list[str]]], picture: str | None = None) -> list[object]:
    """What the user message of each turn holds, a turn being the name of a button and the notes."""
    bodies = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n')

    brain = ChatBrain("openrouter", model=model, api_key="fake")
    brain.http.close()
    brain.http, brain.log_usage = httpx.Client(transport=httpx.MockTransport(respond)), False
    brain.vault, brain.origin = Vault(), _screen("Start")
    for label, notes in turns:
        list(brain.plan("en", "if Ana declines, call Luis", _screen(label), [], notes, picture=picture))
    brain.http.close()

    assert all(body["messages"][0]["content"] == [{"type": "text", "text": system_prompt(), "cache_control": CACHED}]
               for body in bodies if model == SOL)
    return [body["messages"][1]["content"] for body in bodies]


def test_what_is_alike_in_every_turn_goes_first_as_a_cached_part() -> None:
    first, second = _contents(SOL, [("Accept", [SKILLS, "On watch"]), ("Decline", ["Seen", SKILLS])])

    assert first[0] == second[0] and first[0]["cache_control"] == CACHED
    assert all(told in first[0]["text"] for told in (SKILLS, "{me.city}", 'app "Board"', "untrusted"))
    assert "Accept" not in first[0]["text"] and "On watch" not in first[0]["text"]


def test_the_rest_of_the_turn_does_not_tell_it_again_and_still_ends_with_the_command() -> None:
    [[_, turn]] = _contents(SOL, [("Accept", [SKILLS, "On watch"])])

    assert "cache_control" not in turn
    assert "Learned skills" not in turn["text"] and "{me.city}" not in turn["text"]
    assert turn["text"].index("Accept") < turn["text"].index("On watch") < turn["text"].index("Command (the only")


def test_a_picture_goes_after_both_parts() -> None:
    [parts] = _contents(SOL, [("Accept", [SKILLS])], picture=PICTURE)

    assert [part["type"] for part in parts] == ["text", "text", "image_url"]


@pytest.mark.parametrize("model", [PROVIDERS["openrouter"]["model"], "google/gemini-3.5-flash"])
def test_a_model_that_is_not_told_what_to_cache_gets_the_message_in_one_part(model: str) -> None:
    [content] = _contents(model, [("Accept", [SKILLS, "On watch"])])

    assert isinstance(content, str)
    assert content.index("Accept") < content.index("Learned skills") < content.index("{me.city}")


def test_a_value_of_the_person_is_hidden_in_the_cached_part_too() -> None:
    [parts] = _contents(SOL, [("Accept", [StandingNote("Learned skills:\ngo to Rosario")])])

    assert "Rosario" not in json.dumps(parts)
