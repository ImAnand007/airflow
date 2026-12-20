"""A planner round that carries a picture of a surface: what it sends, and what it records.

Fakes only: an httpx MockTransport stands in for the network, and the snapshot is built by hand
(AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import json

import httpx
import pytest

from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.planner import ChatBrain, pictured_frame

PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
SURFACE_FRAME = (0.0, 0.0, 800.0, 600.0)


def surface() -> Element:
    return Element(id=1, role="AXImage", kind="canvas", label="drawing surface 800 wide 600 high",
                   frame=[0.0, 0.0, 800.0, 600.0], in_web=True)


def board() -> Snapshot:
    return Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari"}, window="Board",
                    elements=[
                        surface(),
                        Element(2, "AXGroup", "group", "", frame=[10.0, 10.0, 100.0, 40.0], in_web=True),
                        Element(3, "AXButton", "button", "Undo", frame=[700.0, 10.0, 60.0, 30.0], in_web=True),
                        Element(4, "AXTextField", "textfield", "", frame=[100.0, 500.0, 200.0, 30.0]),
                        Element(5, "AXImage", "icon", "Seven", frame=[50.0, 50.0, 40.0, 40.0],
                                in_web=True, child_derived=True),
                        Element(6, "AXStaticText", "link", "Score", frame=[400.0, 400.0, 80.0, 20.0],
                                in_web=True, seen=True),
                        Element(7, "AXButton", "button", "Outside", frame=[10.0, 700.0, 60.0, 30.0]),
                    ])


def a_window() -> Snapshot:
    return Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder"}, window="Home",
                    elements=[Element(1, "AXButton", "button", "Send"),
                              Element(2, "AXGroup", "group", "", frame=[10.0, 10.0, 100.0, 40.0])])


@pytest.fixture
def seen_bodies():
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))

        return httpx.Response(200, text=STREAM)

    brain = ChatBrain(provider="local", base_url="http://127.0.0.1")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(handler))
    brain.log_usage = False

    yield brain, bodies

    brain.http.close()


def screen_of(body: dict[str, object]) -> str:
    content = body["messages"][-1]["content"]
    text = content[0]["text"] if isinstance(content, list) else content

    return text.split("<screen_data>\n", 1)[1].split("\n</screen_data>", 1)[0]


def test_a_picture_of_a_surface_leaves_the_unnamed_elements_out_of_the_screen(seen_bodies):
    brain, bodies = seen_bodies

    list(brain.plan("en", "draw", board(), [], picture=PICTURE))

    screen = screen_of(bodies[-1])
    assert "#2 group" not in screen and "#5 icon" not in screen and "#6 link" not in screen
    assert '#1 canvas' in screen and '#3 button "Undo"' in screen and "#4 textfield" in screen
    assert '#7 button "Outside"' in screen


def test_the_call_records_how_many_elements_were_sent_and_left_out(seen_bodies):
    brain, _ = seen_bodies

    list(brain.plan("en", "draw", board(), [], picture=PICTURE))

    assert (brain.last.elements_sent, brain.last.elements_dropped) == (4, 3)


def test_without_a_picture_the_call_records_every_element(seen_bodies):
    brain, bodies = seen_bodies

    list(brain.plan("en", "draw", board(), []))

    assert (brain.last.elements_sent, brain.last.elements_dropped) == (7, 0)
    assert '#2 group' in screen_of(bodies[-1])


def test_a_picture_of_a_whole_window_records_no_drop(seen_bodies):
    brain, _ = seen_bodies

    list(brain.plan("en", "send", a_window(), [], picture=PICTURE))

    assert (brain.last.elements_sent, brain.last.elements_dropped) == (2, 0)


def test_pictured_frame_is_the_unique_surface_and_none_for_a_window() -> None:
    assert pictured_frame(board(), PICTURE) == SURFACE_FRAME
    assert pictured_frame(a_window(), PICTURE) is None
    assert pictured_frame(board(), None) is None


def test_a_later_round_of_a_conversation_keeps_the_same_projection(seen_bodies):
    brain, bodies = seen_bodies
    exchange = Conversation("SYS")

    list(brain.plan("en", "draw", board(), [], conversation=exchange, picture=PICTURE))
    exchange.answered("press #1")
    list(brain.plan("en", "draw", board(), ["press #1"], conversation=exchange, picture=PICTURE))

    screen = screen_of(bodies[-1])
    assert "#2 group" not in screen and "#5 icon" not in screen
    assert "The screen now:" in bodies[-1]["messages"][-1]["content"][0]["text"]
    assert "The screen changed since the last round:" not in bodies[-1]["messages"][-1]["content"][0]["text"]
