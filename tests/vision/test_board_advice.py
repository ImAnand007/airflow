from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.actions import Action, ParseError, parse_line
from runtime.answerrequest import AnswerRequest
from runtime.executor import DONE, Executor
from runtime.marks import PointingBrain
from runtime.perception.regions import regions_for
from runtime.safety import AllowAll
from runtime.snapshot import Element, Snapshot
from tests.actions.test_marks import RecordingOverlay
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Planner, named_window, pixels_for
from tests.vision.test_visual_dispatch import LocalSession


def board() -> Snapshot:
    surface = Element(1, "AXWindow", "canvas", "Board", seen=True, frame=[90, 45, 800, 600])
    return Snapshot(app={"pid": 3}, elements=[surface])


@pytest.mark.parametrize("text,language", [("Qué jugada me recomendás hacer", "es"),
                                            ("What move should I play?", "en")])
def test_advice_allows_annotations_without_moving_a_piece(text: str, language: str) -> None:
    request = AnswerRequest(text, language)
    assert request.advice
    assert request.allows(Action("draw", target=1, shape="arrow"), board())
    for line in ("press #1 33 44", "drag #1 33 44 77 88", "key enter", 'type "move"'):
        assert not request.allows(parse_line(line), board())


def test_mark_uses_the_picture_origin_and_never_clicks() -> None:
    overlay = RecordingOverlay()
    executor = Executor(SimpleNamespace(), AllowAll(), overlay=overlay)
    executor.point_origin = [80, 35, 820, 620]
    line = 'draw arrow #1 300 200 "1"'
    action = parse_line(line)
    assert action.line() == line
    region, = regions_for(action, board(), executor.point_origin)
    result = executor.run(action, board(), "en")

    assert result.status == DONE
    assert len(overlay.calls) == 1
    assert overlay.calls[0][:4] == ("draw", "arrow", list(region), "1")


@pytest.mark.parametrize("line", ["draw arrow #1 800 200", "draw circle #1 200 600"])
def test_an_out_of_bounds_mark_never_reaches_the_overlay(line: str) -> None:
    overlay = RecordingOverlay()
    executor = Executor(SimpleNamespace(), AllowAll(), overlay=overlay)
    action = parse_line(line)

    assert regions_for(action, board()) is None
    assert executor.run(action, board(), "en").status != DONE
    assert not overlay.calls


@pytest.mark.parametrize("line", ["draw arrow #1 40", "draw #1 40 50", 'press #1 40 50 "text"'])
def test_incomplete_points_and_labels_on_clicks_remain_invalid(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_pointing_preserves_coordinates_and_forwards_the_picture() -> None:
    planner = Planner(["press #1 150 250"])
    wrapped = PointingBrain(planner, "arrow")
    actions = list(wrapped.plan("en", "point here", board(), [], picture="synthetic"))

    assert planner.turns[0]["picture"] == "synthetic"
    assert [action.line() for action in actions] == ["draw arrow #1 150 250"]


@pytest.mark.parametrize("prefix", ["", "long\n"])
def test_a_drag_proposed_as_advice_becomes_two_marks_on_the_pictured_surface(prefix: str) -> None:
    window = named_window()
    reader = PictureReader(window)
    overlay = RecordingOverlay()
    executor = Executor(reader, AllowAll(), overlay=overlay)
    planner = Planner([prefix + 'drag #12 200 400 200 300\nanswer "Try this move."\ndone'])
    session = LocalSession(planner, executor, reader, log=lambda *_: None, watch_factory=lambda: None, settle_s=0)
    session.picture_request = picture_request(reader, pixels_for(window), lambda: True)
    report = session.handle("Qué jugada me recomendás hacer", "es")

    assert report.answer == "Try this move."
    assert [call[0] for call in overlay.calls] == ["draw", "draw"]
    assert report.executed == ['draw circle #12 200 400 "1"', 'draw arrow #12 200 300 "2"']
