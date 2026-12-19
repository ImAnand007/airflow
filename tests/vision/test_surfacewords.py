"""A thing on a surface named by the words drawn on it is pressed with no model. Fakes only."""
import pytest

from runtime import surfacewords
from runtime.fast import BRAIN

BOARD = [("Start", [380.0, 300.0, 60.0, 20.0]), ("Pause", [590.0, 300.0, 60.0, 20.0]),
         ("Save as draft", [800.0, 300.0, 120.0, 20.0]), ("Save", [800.0, 300.0, 40.0, 20.0])]


@pytest.mark.parametrize("said, code, words", [
    ("apretá el botón Pause", "es", {"el", "boton", "pause"}),
    ("che, tocá Start", "es", {"start"}),
    ("press the pause button", "en", {"the", "pause", "button"}),
    ("escribí Pause", "es", None),                 # not a press
    ("apretá", "es", None),                        # nothing named
])
def test_the_words_after_a_verb_that_presses(said, code, words):
    assert surfacewords.pressed_words(said, code) == words


def test_the_one_drawn_text_whose_every_word_was_said_is_the_one():
    assert surfacewords.named(BOARD, {"el", "boton", "pause"})[0] == "Pause"
    assert surfacewords.named(BOARD, {"save", "as", "draft"})[0] == "Save as draft"       # the most words win
    assert surfacewords.named(BOARD, {"save"})[0] == "Save"
    assert surfacewords.named(BOARD, {"the", "green", "triangle"}) is None                 # nothing says that


def test_two_places_that_say_the_same_are_not_guessed_between():
    twice = [("Delete", [100.0, 100.0, 60.0, 20.0]), ("Delete", [100.0, 400.0, 60.0, 20.0])]

    assert surfacewords.named(twice, {"delete"}) is None


def test_a_drawn_letter_or_article_is_nobodys_name_but_ok_is():
    assert surfacewords.named([("el", [0.0, 0.0, 10.0, 10.0])], {"el", "boton"}) is None
    assert surfacewords.named([("OK", [0.0, 0.0, 20.0, 10.0])], {"ok"})[0] == "OK"


def test_nothing_is_read_when_the_screen_may_not_be_looked_at():
    assert surfacewords.drawn(7, [0.0, 0.0, 100.0, 100.0], allowed=lambda: False) == []
    assert surfacewords.drawn(7, [0.0, 0.0, 100.0, 100.0], grab=lambda pid: (None, None), allowed=lambda: True) == []


# ------------------------------------------------------------------------------- in the command
def live_on_a_board(monkeypatch, said, drawn):
    from tests.support.live_board import BOARD, BoardReader, Watch, arm_pre_read, drawn_page
    from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession, action
    from runtime.live import LiveCommand
    monkeypatch.setattr(surfacewords, "drawn", lambda pid, frame: drawn)
    ex, session, cloud = FakeExecutor(), FakeSession([]), Cloud([action("press #1 5 5")])
    lc = LiveCommand(session, ex, router=FakeRouter({said: [(0, "other", BRAIN, None, said)]}), log=lambda *_: None, cloud=cloud)
    snap = drawn_page()                              # its surface is at [0, 100, 1200, 700]
    snap.binding = BOARD
    arm_pre_read(lc, snap, BoardReader(), Watch(False))
    return lc, ex, session, cloud


def test_a_drawn_button_named_by_its_words_is_pressed_with_no_model(monkeypatch):
    lc, ex, session, cloud = live_on_a_board(monkeypatch, "press the pause button", BOARD)

    report = lc.finish("press the pause button", "en")

    assert ex.ran == ["press #1 620 210"]            # the middle of "Pause", counted from the surface's corner
    assert session.calls == [] and cloud.calls == [] and not report.cloud_calls


def test_what_is_not_drawn_in_words_goes_the_usual_way(monkeypatch):
    lc, ex, session, cloud = live_on_a_board(monkeypatch, "press the green triangle", BOARD)

    lc.finish("press the green triangle", "en")

    assert "press #1 620 210" not in ex.ran and len(session.calls) + len(cloud.calls) >= 1


def test_a_control_that_has_that_name_wins_over_the_drawing(monkeypatch):
    lc, ex, session, cloud = live_on_a_board(monkeypatch, "press share", [("Share", [300.0, 300.0, 60.0, 20.0])])

    lc.finish("press share", "en")

    assert not any(line.startswith("press #1 ") for line in ex.ran)
