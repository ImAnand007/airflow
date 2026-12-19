import types

import pytest

from runtime.actions import TREE_CHANGING, ParseError, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, NOOP, Executor
from runtime.fast import config
from runtime.safety import AllowAll

DRAW_MS = float(config()["marks"]["draw_ms"])
NOTE_MS = float(config()["marks"]["note_ms"])


class RecordingOverlay:
    """An overlay that remembers every call instead of showing anything."""

    def __init__(self):
        self.calls = []

    def draw(self, shape, frame, text="", ms=None):
        self.calls.append(("draw", shape, list(frame), text, ms))

    def note(self, text, frame=None, ms=None):
        self.calls.append(("note", text, None if frame is None else list(frame), ms))

    def erase(self):
        self.calls.append(("erase",))


def screen() -> Snapshot:
    return Snapshot(app={"name": "Mail", "bundle_id": "mail", "pid": 1}, elements=[
        Element(1, "AXButton", "button", "Enviar", frame=[10.0, 20.0, 30.0, 40.0]),
    ])


def execute(line: str, overlay):
    return Executor(types.SimpleNamespace(), AllowAll(), overlay=overlay).run(parse_line(line), screen(), "es")


# ------------------------------------------------------------------ the action lines
@pytest.mark.parametrize("line", [
    'draw circle #12 "acá"',
    "draw box #3",
    "draw underline #1",
    "draw highlight #9",
    'draw arrow #4 "1. Exportar"',
    'draw text #2 "Nombre"',
    'note "Te escucho."',
    'note #8 "Este botón exporta"',
    "erase",
])
def test_every_new_line_round_trips(line):
    action = parse_line(line)

    assert action.line() == line
    assert parse_line(action.line()) == action


@pytest.mark.parametrize("line", [
    "draw", "draw #1", "draw spiral #1", "draw circle", 'draw circle "acá"', 'draw circle #1 extra',
    "note", "note #1", 'note box #1 "x"', "note #1 all",
    "erase now", 'erase "x"', "erase #1",
])
def test_a_malformed_new_line_is_rejected(line):
    with pytest.raises(ParseError):
        parse_line(line)


def test_marks_never_change_what_the_screen_offers():
    for verb in ("draw", "note", "erase"):
        assert verb not in TREE_CHANGING


# ------------------------------------------------------------------ the executor
def test_the_executor_draws_the_shape_on_the_element_with_its_label():
    overlay = RecordingOverlay()

    result = execute('draw arrow #1 "Enviar"', overlay)

    assert result.status == DONE
    assert overlay.calls == [("draw", "arrow", [10.0, 20.0, 30.0, 40.0], "Enviar", DRAW_MS)]


def test_the_executor_draws_a_highlight_with_no_label():
    overlay = RecordingOverlay()

    execute("draw highlight #1", overlay)

    assert overlay.calls == [("draw", "highlight", [10.0, 20.0, 30.0, 40.0], "", DRAW_MS)]


def test_a_note_alone_is_a_bubble_with_no_frame():
    overlay = RecordingOverlay()

    result = execute('note "Te escucho."', overlay)

    assert result.status == DONE
    assert overlay.calls == [("note", "Te escucho.", None, NOTE_MS)]


def test_a_note_beside_an_element_carries_its_frame():
    overlay = RecordingOverlay()

    execute('note #1 "Este botón exporta"', overlay)

    assert overlay.calls == [("note", "Este botón exporta", [10.0, 20.0, 30.0, 40.0], NOTE_MS)]


def test_erase_takes_every_mark_away():
    overlay = RecordingOverlay()

    result = execute("erase", overlay)

    assert result.status == DONE
    assert overlay.calls == [("erase",)]


@pytest.mark.parametrize("line", ['draw circle #1 "acá"', 'note "Te escucho."', "erase"])
def test_without_an_overlay_a_mark_is_a_no_op_that_says_so(line):
    result = execute(line, None)

    assert result.status == NOOP
    assert result.detail == "no overlay"
    assert result.ok
