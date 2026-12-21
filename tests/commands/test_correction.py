from __future__ import annotations

import pytest

from runtime import me
from runtime.fast import BRAIN, READY
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen

WRONG = "that was wrong"
TABLE = {
    "make a folder": [(0, "other", BRAIN, None, "make a folder")],
    "open notes": [(0, "open", READY, 'open_app "Notes"', "open notes")],
    WRONG: [(0, "recipe", READY, None, WRONG, 0, "", 0, ("@forget", 'answer "Done, I forgot it."'))],
}


class RecordingCourse:
    def __init__(self, name: str, forgotten: list[str]) -> None:
        self.name, self.forgotten = name, forgotten

    def forget(self) -> None:
        self.forgotten.append(self.name)

    def leave(self) -> None:
        self.forgotten.append(f"pending {self.name}")


class LearningSession(FakeSession):
    """A session whose every task leaves two courses, as a clause that was tried twice does."""

    def __init__(self) -> None:
        super().__init__([action("press #1")])
        self.forgotten: list[str] = []

    def handle(self, *given, **named):
        self.courses += [RecordingCourse(name, self.forgotten) for name in ("first", "second")]
        return super().handle(*given, **named)


@pytest.fixture
def live():
    command = LiveCommand(LearningSession(), FakeExecutor(), router=FakeRouter(TABLE), log=lambda *_: None,
                          decide=lambda note: None, forget=lambda: 0, vault_factory=lambda: me.Vault({}))
    yield command
    command.close()


def say(live: LiveCommand, *sentences: str) -> list[str]:
    for sentence in sentences:
        live.start()
        live.finish(sentence, "en")

    return live.session.forgotten


def test_that_was_wrong_reaches_everything_the_last_command_learned_or_ran_the_latest_first(live) -> None:
    assert say(live, "make a folder", WRONG) == ["second", "first"]


def test_that_was_wrong_twice_forgets_once(live) -> None:
    assert say(live, "make a folder", WRONG, WRONG) == ["second", "first"]


def test_that_was_wrong_after_a_command_that_learned_nothing_forgets_nothing(live) -> None:
    assert say(live, "make a folder", "open notes", WRONG) == []


def test_speech_that_did_nothing_does_not_hide_the_last_command(live) -> None:
    live.finish("make a folder", "en")
    live.start()
    live.cancel()

    assert say(live, "", WRONG) == ["second", "first"]


def test_a_cleared_history_leaves_nothing_to_correct_and_nothing_still_to_be_learned(live) -> None:
    say(live, "make a folder")
    live.clear_history()

    assert say(live, WRONG) == ["pending first", "pending second"]
