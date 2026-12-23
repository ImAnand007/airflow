from __future__ import annotations

from pathlib import Path

import pytest

from runtime.actions import Action, parse_line
from runtime.executor import Executor
from runtime.result import DONE, FAILED, STOPPED, Result
from runtime.safety import AllowAll
from tests.moving.worlds import page
from tests.support.vision_capture import PictureReader


class Review:
    """What checks a line before it runs, which breaks in a way nobody expects."""

    def __init__(self, executor: Executor, presses_stop: bool = False) -> None:
        self.executor, self.presses_stop, self.is_broken = executor, presses_stop, True

    def allows(self, action: Action, snapshot: object) -> bool:
        if self.presses_stop:
            self.executor.stop.set()
        if self.is_broken:
            raise KeyError("a word of the screen")

        return False


@pytest.fixture
def executor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Executor:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))

    return Executor(PictureReader(page()), AllowAll())


def test_what_breaks_before_an_action_fails_that_action_alone(executor: Executor, tmp_path: Path) -> None:
    executor.review = review = Review(executor)

    broken = executor.run(parse_line("key down"), page(), "en")
    review.is_broken = False
    after = executor.run(parse_line("key down"), page(), "en")

    assert broken.status == FAILED and "this Mac failed while it did this (KeyError)" in broken.detail
    assert after.detail == "the proposed action does not match the request or current screen"
    assert "a word of the screen" not in (tmp_path / "failures.jsonl").read_text()


def test_a_stop_while_an_action_breaks_is_a_stop(executor: Executor) -> None:
    executor.review = Review(executor, presses_stop=True)

    assert executor.run(parse_line("key down"), page(), "en").status == STOPPED


@pytest.mark.parametrize("line", ["steer #1 350 480", "place #1 350 1", "aim #1 660 630 500 200", "hit #1 350 480"])
def test_a_line_that_moves_what_goes_by_itself_says_what_it_needs_when_its_window_cannot_take_it(
        executor: Executor, line: str) -> None:
    refused = executor.run(parse_line(line), page(), "en")

    assert refused.status == FAILED and "text field" in refused.detail and "attribute" not in refused.detail


def test_a_moment_that_breaks_fails_its_line(executor: Executor) -> None:
    class Moment:
        unmet = ""

        def is_same_window(self) -> bool:
            raise OSError("no answer")

    assert executor.run(parse_line("key down"), page(), "en", moment=Moment()).status == FAILED


def test_a_line_that_runs_is_left_as_it_is(executor: Executor) -> None:
    class Moment:
        unmet = ""

        def is_same_window(self) -> bool:
            return True

        def arrive(self) -> bool:
            return True

        def steer(self, host: object, action: Action, snapshot: object) -> Result:
            return Result(DONE, action.line(), "it got to 1 of 1 points")

    result = executor.run(parse_line("steer #1 350 480"), page(), "en", moment=Moment())

    assert result.status == DONE and result.detail == "it got to 1 of 1 points"
