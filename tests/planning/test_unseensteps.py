from __future__ import annotations

from collections.abc import Callable

from runtime.actions import Action
from runtime.progress.messages import NO_EFFECT, STUCK
from runtime.result import Result
from runtime.snapshot import Snapshot
from tests.planning.test_gestureflow import CanvasSession, Paint
from tests.planning.test_progress import PicturePlanner

NOWHERE = "none"


class Drawing(Paint):
    draws: Callable[[str], bool] = staticmethod(lambda line: True)

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Draw a new patch on the canvas for each line that moves something."""
        if self.draws(action.line()):
            left = 300 + 100 * len(self.lines)
            self.pixels.image.paste("black", (left, 300, left + 90, 480))

        return super().run(action, snapshot, language)


def drawing_session(*replies: str) -> CanvasSession:
    session = CanvasSession(replies[0], NOWHERE)
    session.brain = PicturePlanner([*replies, "done"])
    session.ex = Drawing(session.ex.pixels, NOWHERE)

    return session


def test_keys_that_only_redraw_a_canvas_are_not_called_ineffective() -> None:
    session = drawing_session("key left\nkey up\nkey left")

    report = session.handle("play", "en")

    assert session.ex.lines == ["key left", "key up", "key left"]
    assert NO_EFFECT not in str(session.brain.histories)
    assert report.finished and report.no_effect_steps == 0


def test_the_same_key_many_times_on_a_canvas_runs_when_each_redraws_it() -> None:
    session = drawing_session("\n".join(["key left"] * 5))
    session.ex.draws = lambda _: len(session.ex.lines) < 5

    session.handle("play", "en")

    assert session.ex.lines == ["key left"] * 5


def test_two_drags_of_one_reply_both_run_on_a_canvas() -> None:
    session = drawing_session("drag #1 80 80 200 200\ndrag #1 300 80 400 300")
    session.ex.draws = lambda _: False

    session.handle("draw", "en")

    assert session.ex.lines == ["drag #1 80 80 200 200", "drag #1 300 80 400 300"]


def test_a_blocked_key_repeated_in_one_reply_leads_to_another_direction() -> None:
    session = drawing_session("key left\nkey left\nkey left", "key down")
    session.ex.draws = lambda line: line == "key down"

    report = session.handle("play", "en")

    assert session.ex.lines == ["key left"] * 3 + ["key down"]
    assert "Choose another approach" in str(session.brain.histories[1])
    assert report.finished and not report.error


def test_a_planner_that_repeats_a_blocked_key_after_being_told_is_stopped() -> None:
    session = drawing_session(*["key left\nkey left\nkey left"] * 5)
    session.ex.draws = lambda _: False

    report = session.handle("play", "en")

    assert report.error == STUCK
    assert len(session.brain.histories) == 2


def test_a_click_that_also_renames_a_control_of_the_page_does_not_end_the_task() -> None:
    session = drawing_session("press #1 80 80\npress #1 500 300", "press #1 300 300")
    session.ex.draws = lambda _: False
    run = session.ex.run

    def counts(action: Action, snapshot: Snapshot, language: str) -> Result:
        """Draw where the click lands and name what it uncovered in a control of the page, as a game does."""
        result = run(action, snapshot, language)
        left, top = (2 * (100 + place) for place in action.start)
        session.ex.pixels.image.paste("black", (left - 40, top - 40, left + 40, top + 40))
        session.reader.snapshot.elements[1].label = f"Card {len(session.ex.lines)}"
        return result

    session.ex.run = counts

    report = session.handle("play", "en")

    assert not report.error
    assert session.ex.lines == ["press #1 80 80", "press #1 500 300", "press #1 300 300"]


def test_keys_that_redraw_a_canvas_are_still_effective_after_one_that_also_renamed_a_control() -> None:
    session = drawing_session("\n".join(["key down"] * 4))
    run = session.ex.run

    def saves(action: Action, snapshot: Snapshot, language: str) -> Result:
        """Say that the document is being saved on the first key only, as an editor of a page does."""
        session.reader.snapshot.elements[1].label = "Saving"
        return run(action, snapshot, language)

    session.ex.run = saves

    report = session.handle("move it down", "en")

    assert session.ex.lines == ["key down"] * 4
    assert NO_EFFECT not in str(session.brain.histories)
    assert report.finished and report.no_effect_steps == 0
