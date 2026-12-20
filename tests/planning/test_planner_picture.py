"""The picture the planner is given for one turn: it rides on the last user message only.

Fakes only: an httpx MockTransport stands in for the network (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import json

import httpx
import pytest

from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.planner import ChatBrain, system_prompt, user_message

PICTURE = "data:image/jpeg;base64,AAAA"


def a_closed_stream() -> bytes:
    return b"data: [DONE]\n\n"


@pytest.fixture
def seen_bodies():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, content=a_closed_stream())

    brain = ChatBrain(provider="local", base_url="http://127.0.0.1")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(handler))

    yield brain, bodies

    brain.http.close()


def front_window() -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome"},
                    elements=[Element(1, "AXButton", "button", "Send")])


def planned(brain, picture=None) -> list:
    return list(brain.plan("en", "open the first post", front_window(), [], picture=picture))


def the_message_the_planner_would_read() -> str:
    return user_message("en", "open the first post", front_window(), [], private=False, notes=None,
                        values=True, vault=None, cloud=False)


def test_a_picture_travels_as_a_list_with_the_text_part_first(seen_bodies):
    brain, bodies = seen_bodies

    planned(brain, picture=PICTURE)

    content = bodies[-1]["messages"][-1]["content"]
    assert isinstance(content, list)

    assert content[0] == {"type": "text", "text": the_message_the_planner_would_read()}
    assert content[1] == {"type": "image_url", "image_url": {"url": PICTURE}}


def test_without_a_picture_the_user_message_is_the_plain_string_it_was(seen_bodies):
    brain, bodies = seen_bodies

    planned(brain)

    assert bodies[-1]["messages"][-1]["content"] == the_message_the_planner_would_read()


def test_the_system_message_is_identical_with_and_without_a_picture(seen_bodies):
    brain, bodies = seen_bodies

    planned(brain)
    planned(brain, picture=PICTURE)

    expected = {"role": "system", "content": system_prompt()}
    assert bodies[0]["messages"][0] == expected
    assert bodies[1]["messages"][0] == expected


def test_the_picture_sits_on_the_last_message_only(seen_bodies):
    brain, bodies = seen_bodies

    planned(brain, picture=PICTURE)

    messages = bodies[-1]["messages"]
    assert all(isinstance(message["content"], str) for message in messages[:-1])
    assert isinstance(messages[-1]["content"], list)


def test_a_picture_rides_only_on_the_newest_turn_of_a_conversation(seen_bodies):
    brain, bodies = seen_bodies
    exchange = Conversation(system_prompt())

    list(brain.plan("en", "open the first post", front_window(), [], conversation=exchange,
                    picture=PICTURE))
    exchange.answered("press #1")
    list(brain.plan("en", "open the first post", front_window(), ["press #1"], conversation=exchange,
                    picture=PICTURE))

    sent = bodies[-1]["messages"]
    assert [message["role"] for message in sent] == ["system", "user", "assistant", "user"]
    assert isinstance(sent[-1]["content"], list)
    assert all(isinstance(message["content"], str) for message in exchange.messages)
