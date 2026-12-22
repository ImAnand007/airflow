from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import preferences
from runtime.fast import config
from runtime.snapshot import Element

from .test_session_marking import MarkSession, World, is_marked, make_snapshot


@pytest.fixture(autouse=True)
def looking(monkeypatch: pytest.MonkeyPatch):
    preferences.reset()
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    yield
    preferences.reset()


def test_the_second_click_of_a_reply_is_marked_when_the_first_one_listed_a_new_control() -> None:
    window = make_snapshot()
    window.elements = [replace(window.elements[1], id=1)]
    card = Element(2, "AXImage", "image", "Star", frame=[90.0, 90.0, 60.0, 60.0], handle="star", in_web=True)
    turned = replace(window, elements=[*window.elements, card])
    world = World()
    world.upcoming = [window]
    session = MarkSession(world, ["press #2 100 90\npress #2 300 200", "done"])
    session.ex.after = [lambda: world.upcoming.append(turned)]

    session.handle("turn two cards", "en")

    assert session.ex.lines == ["press #2 100 90", "press #3 300 200"]
    assert is_marked(session.planner.turns[1])
