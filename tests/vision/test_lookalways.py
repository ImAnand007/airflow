"""A picture on every planner turn, the allowance that follows the turns, and reuse of an
unchanged picture. Fakes only: no screen is captured.
"""
import pytest

import runtime.session as S
from runtime import look, longtask, preferences
from runtime.actions import parse
from runtime.fast import config
from runtime.longtask import MOST_PICTURES
from runtime.planner import Call
from runtime.picturebudget import PictureBudget
from runtime.session import Session
from tests.support.vision_capture import PictureReader
from tests.vision.test_look import Hands, named_window, pixels_for, session_on, whiteboard
from tests.vision.test_picturebudget import Screen, _snapshot, _unsafe_reads

IDENTITY_ONLY_UNSAFE = (0, 1)   # a missing bundle, an address with a user


@pytest.fixture
def seeing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable picture consent for this test."""
    monkeypatch.setenv("FREEFALL_LOOK", "1")


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_looking_follows_the_persons_choice_when_the_environment_is_silent(monkeypatch, tmp_path):
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    preferences.save(preferences.Preferences(look=False), str(tmp_path / "settings.json"))
    assert look.is_enabled() is False
    preferences.save(preferences.Preferences(look=True), str(tmp_path / "settings.json"))

    assert look.is_enabled() is True


def test_a_window_that_names_its_controls_is_pictured_every_turn_with_look_always(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["done"])

    report = session.handle("press the red icon", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [True]
    assert report.pictures == 1 and 12 in planner.turns[0]["elements"]


def test_a_named_window_without_look_always_is_looked_at_only_when_the_planner_asks(monkeypatch, seeing):
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": False, "strict": True})
    session, planner = session_on(monkeypatch, named_window, ["look", "press #12 300 200\ndone"])

    report = session.handle("press the red icon", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [False, True]
    assert 12 not in planner.turns[0]["elements"] and 12 in planner.turns[1]["elements"]
    assert any("#12 " in note and "50 points" in note for note in planner.turns[1]["notes"])
    assert report.pictures == 1 and session.ex.ran == ["press #12 300 200"]


def test_look_always_is_the_shipped_setting_until_the_person_chooses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    assert look.always() is True

    monkeypatch.setitem(config(), "look", {"enabled": True, "always": False, "strict": True})
    assert look.always() is False


def test_look_always_follows_the_person_over_the_shipped_setting(monkeypatch, tmp_path):
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    preferences.save(preferences.Preferences(look_always=False), str(tmp_path / "settings.json"))

    assert look.always() is False


def test_a_saved_look_always_change_applies_to_the_next_call(monkeypatch, tmp_path):
    path = str(tmp_path / "settings.json")
    preferences.save(preferences.Preferences(look_always=True), path)
    assert look.always() is True

    preferences.save(preferences.Preferences(look_always=False), path)

    assert look.always() is False


def test_a_saved_look_always_off_turns_the_every_turn_picture_off(monkeypatch, seeing, tmp_path):
    preferences.save(preferences.Preferences(look_always=False), str(tmp_path / "settings.json"))
    session, planner = session_on(monkeypatch, named_window, ["done"])

    report = session.handle("press the red icon", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [False]
    assert report.pictures == 0 and session.ex.pixels.grabs == 0


def test_with_looking_off_a_saved_look_always_takes_no_picture(monkeypatch, tmp_path):
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    preferences.save(preferences.Preferences(look=False, look_always=True), str(tmp_path / "settings.json"))
    session, planner = session_on(monkeypatch, named_window, ["done"])

    report = session.handle("press the red icon", "en")

    assert all(turn["picture"] is None for turn in planner.turns)
    assert report.pictures == 0 and session.ex.pixels.grabs == 0


def test_always_taking_a_picture_needs_the_consent_to_look(monkeypatch, tmp_path):
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    preferences.save(preferences.Preferences(look=False, look_always=True), str(tmp_path / "settings.json"))

    assert look.always() is False


def test_the_environment_turning_looking_off_wins_over_look_always(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    preferences.save(preferences.Preferences(look=True, look_always=True), str(tmp_path / "settings.json"))

    assert look.is_enabled() is False
    assert look.always() is False


def test_a_picture_is_taken_on_every_round_of_a_task(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["press #1", "press #2", "done"])

    report = session.handle("press the red icons", "en")

    assert len(planner.turns) == 3
    assert all(turn["picture"] and turn["picture"].startswith("data:image/jpeg") for turn in planner.turns)
    assert report.pictures == 3 and report.picture_failures == []


class TextOnly:
    """A planner whose call cannot be handed a picture."""

    cloud = True

    def __init__(self, replies) -> None:
        self.replies, self.last = list(replies), Call()

    def plan(self, lang, transcript, snap, history, notes=None):
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


def test_a_brain_that_cannot_take_a_picture_never_gets_one(monkeypatch, seeing):
    monkeypatch.setattr(S, "watches", lambda: None)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    snapshot = whiteboard()
    session = Session(TextOnly(["look", "done"]), Hands(pixels_for(snapshot)), PictureReader(snapshot), log=lambda *_: None)

    report = session.handle("delete the box that says Voz", "en")

    assert report.pictures == 0 and session.ex.pixels.grabs == 0


class SteadyWatch:
    """An app watch that never reports a change."""

    def changed_since(self, mark: int) -> bool:
        return False


class ChangingWatch(SteadyWatch):
    def changed_since(self, mark: int) -> bool:
        return True


def test_a_window_that_does_not_change_is_pictured_once_for_a_task(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["press #1", "press #2", "done"])
    watch = SteadyWatch()
    session._listen = lambda snap, front=False: (watch, 0)
    session._read_front = lambda heard: named_window()

    report = session.handle("press the red icons", "en")

    assert report.pictures == 3 and session.picture_request.budget.taken == 1
    assert session.ex.pixels.grabs >= 3
    assert session.ex.ran == ["press #1", "press #2"]
    assert [turn["picture"] is not None for turn in planner.turns] == [True, True, True]


def test_a_picture_is_reused_while_the_app_reports_no_change() -> None:
    screen = Screen(*[_snapshot() for _ in range(4)])
    request = look.PictureRequest(screen, PictureBudget())
    heard = (SteadyWatch(), 0)
    first = request.take_reusing(_snapshot(), heard)
    assert first is not None and request.ok_to_send(_snapshot(), first)

    again = request.take_reusing(_snapshot(), heard)

    assert again is first and screen.grabs == 1
    assert request.ok_to_send(_snapshot(), again)


def test_a_picture_is_taken_again_once_the_app_reports_a_change() -> None:
    screen = Screen(*[_snapshot() for _ in range(6)])
    request = look.PictureRequest(screen, PictureBudget())
    heard = (ChangingWatch(), 0)
    first = request.take_reusing(_snapshot(), heard)
    assert first is not None

    again = request.take_reusing(_snapshot(), heard)

    assert again is not None and again is not first and screen.grabs == 2


def test_without_strict_only_identity_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})

    for index, read in enumerate(_unsafe_reads()):
        screen = Screen(read, read)
        request = look.PictureRequest(screen, PictureBudget())

        picture = request.take(read)

        if index in IDENTITY_ONLY_UNSAFE:
            assert picture is None and screen.grabs == 0
        else:
            assert picture is not None and screen.grabs == 1


def test_the_picture_allowance_follows_the_round_allowance() -> None:
    short = longtask.Budget(6, MOST_PICTURES)
    long = longtask.Budget(6, MOST_PICTURES)
    long.lengthen()

    assert short.pictures >= short.rounds
    assert long.pictures == long.rounds == 300
