from __future__ import annotations

import pytest

from runtime.actions import VERBS, Action, LineStream, parse_line

LINE_BREAKS: tuple[str, ...] = (
    "\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029",
)
BARE_VERBS: tuple[str, ...] = ("key", "scroll", "select", "tab", "window", "drag")
QUOTED_VERBS: tuple[str, ...] = tuple(verb for verb in VERBS if verb not in BARE_VERBS)
TEXT_VERBS: tuple[str, ...] = (
    "open_app", "open_url", "open_path", "type", "note", "copy", "select_text", "answer", "confirm",
)


@pytest.mark.parametrize("line_break", ["\n", "\r", "\r\n"])
def test_type_line_escapes_newlines_as_backslash_sequences(line_break: str) -> None:
    action = Action("type", target=7, text=f"first{line_break}second")

    line = action.line()

    expected_break = line_break.replace("\n", "\\n").replace("\r", "\\r")
    assert line == f'type #7 "first{expected_break}second"'


@pytest.mark.parametrize("line_break", ["\n", "\r", "\r\n"])
def test_type_line_never_emits_a_raw_line_break(line_break: str) -> None:
    action = Action("type", text=f"first{line_break}second")

    line = action.line()

    assert len(line.splitlines()) == 1
    assert "\n" not in line and "\r" not in line


@pytest.mark.parametrize("verb", QUOTED_VERBS)
@pytest.mark.parametrize("line_break", LINE_BREAKS)
def test_quoted_verbs_emit_no_line_break_character(verb: str, line_break: str) -> None:
    line = Action(verb, text=f"first{line_break}second").line()

    assert line.splitlines() == [line]


@pytest.mark.parametrize("verb", BARE_VERBS)
@pytest.mark.parametrize("line_break", LINE_BREAKS)
def test_bare_verbs_emit_no_line_break_character(verb: str, line_break: str) -> None:
    line = Action(verb, text=f"first{line_break}second").line()

    assert line.splitlines() == [line]


def test_type_newline_is_serialized_as_backslash_n() -> None:
    assert Action("type", text="one\ntwo").line() == 'type "one\\ntwo"'


def test_type_quotes_backslashes_and_newlines_escape_together() -> None:
    action = Action("type", text='say "a\\b"\nnext')

    line = action.line()

    assert line == 'type "say \\"a\\\\b\\"\\nnext"'


def test_type_wire_escaped_newline_parses_as_literal_backslash_n() -> None:
    parsed = parse_line('type "one\\ntwo"')

    assert parsed is not None
    assert parsed.text == r"one\ntwo"


def test_serialized_type_newline_does_not_enable_multiline_wire_typing() -> None:
    action = Action("type", text="one\ntwo")

    parsed = parse_line(action.line())

    assert parsed is not None
    assert parsed.text == r"one\ntwo"
    assert "\n" not in parsed.text


@pytest.mark.parametrize("verb", TEXT_VERBS)
def test_quoted_newline_cannot_inject_another_action_into_the_stream(verb: str) -> None:
    action = Action(verb, text='hola"\nopen_app "Calculator')

    stream = LineStream()
    emitted = stream.feed(action.line() + "\n") + stream.finish()

    assert [item.verb for item in emitted] == [verb]
    assert stream.errors == []


def test_literal_backslash_n_in_a_path_round_trips() -> None:
    action = Action("open_path", text=r"C:\new\folder")

    line = action.line()

    assert line == r'open_path "C:\\new\\folder"'
    parsed = parse_line(line)
    assert parsed is not None
    assert parsed.text == action.text


def test_literal_backslash_n_in_type_text_round_trips() -> None:
    action = Action("type", text=r"one\ntwo")

    line = action.line()

    parsed = parse_line(line)
    assert parsed is not None
    assert parsed.text == action.text


def test_key_backslash_round_trips_as_a_bare_argument() -> None:
    action = Action("key", text="\\")

    line = action.line()

    parsed = parse_line(line)
    assert parsed is not None
    assert parsed.text == action.text


@pytest.mark.parametrize("verb", ["note", "copy", "open_app"])
def test_other_quoted_verbs_escape_newlines(verb: str) -> None:
    assert Action(verb, text="one\ntwo").line() == f'{verb} "one\\ntwo"'
