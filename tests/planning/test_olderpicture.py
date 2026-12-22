from __future__ import annotations

import pytest

from runtime import preferences
from runtime.actions import Action
from runtime.fast import config
from runtime.progress.effectmark import NO_EFFECT_MARK
from runtime.progress.messages import NO_EFFECT
from runtime.result import Result
from runtime.snapshot import Snapshot
from tests.planning.test_gestureflow import CanvasSession, Paint
from tests.support.progress_fakes import RecordingPlanner
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import named_window, pixels_for

NOWHERE = "none"


class SeeingPlanner(RecordingPlanner):
    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str], picture: str | None = None) -> list[Action]:
        """Reply the same with and without a picture."""
        return super().plan(language, transcript, snapshot, history)


class NamedControls(Paint):
    window: Snapshot
    renaming: tuple[str, ...] = ()
    drawing: tuple[str, ...] = ()

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Rename a control on the renaming lines and paint a new place on the drawing ones."""
        line = action.line()
        if line in self.renaming:
            self.window.elements[1].label = f"On {len(self.lines)}"
        if line in self.drawing:
            left = 300 + 100 * len(self.lines)
            self.pixels.image.paste("black", (left, 300, left + 90, 480))

        return super().run(action, snapshot, language)


def named_session(*replies: str) -> CanvasSession:
    session = CanvasSession("", NOWHERE)
    window = named_window()
    window.elements[-1].role = "AXCheckBox"     # a window that only has buttons does not show what a step does
    session.reader = PictureReader(window)
    pixels = pixels_for(window)
    session.ex = NamedControls(pixels, NOWHERE)
    session.ex.window = window
    session.ex.renaming = session.ex.drawing = ("press #2",)
    session.brain = SeeingPlanner([*replies, "done"])
    session.picture_request = picture_request(session.reader, pixels, lambda: True)

    return session


def is_told_dead(session: CanvasSession, turn: int, line: str) -> bool:
    """Whether the planner read on that turn that the line changed nothing."""
    return any(entry.startswith(line) and entry.endswith(NO_EFFECT_MARK) for entry in session.brain.histories[turn])


@pytest.fixture
def looks_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn off the picture of every turn for this test."""
    monkeypatch.setenv("AIRFLOW_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": False, "strict": False})
    preferences.reset()


@pytest.mark.usefixtures("looks_when_asked")
@pytest.mark.parametrize("replies", [
    ("look", "press #2", "press #3", "press #2\ndone"),
    ("look", "press #2", "press #2", "press #3", "press #2\ndone"),
    ("look", "press #2\npress #3", "press #2\ndone")])
def test_a_press_without_effect_some_turns_after_a_look_leaves_a_turn_to_recover(replies: tuple[str, ...]) -> None:
    session = named_session(*replies)

    report = session.handle("turn it on", "en")

    assert report.finished and not report.error
    assert session.ex.lines[-2:] == ["press #3", "press #2"]
    assert NO_EFFECT in session.brain.histories[-1]


@pytest.mark.usefixtures("looks_when_asked")
def test_a_key_without_effect_is_not_credited_with_what_an_earlier_turn_drew() -> None:
    session = named_session("look", "press #2", "key down\ndone")

    session.handle("turn it on and move down", "en")

    assert is_told_dead(session, 3, "key down")
