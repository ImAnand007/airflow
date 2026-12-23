from __future__ import annotations

import pytest

from runtime.actions import VERBS, parse_line
from runtime.linegrammar import ARGUMENTS, ReplyFrame, reply_grammar

from tests.support.gbnf import compiled

PLAIN = compiled(reply_grammar(ReplyFrame()))
FRAME = ReplyFrame("<|model|><|text|>", "<|model|><|thought|>", "<|end|><|model|><|text|>")
FRAMED = compiled(reply_grammar(FRAME))
LINES = (
    'open_app "Notes"', 'open_url "https://example.com"', 'open_url "https://example.com" tab',
    'open_path "~/Downloads"', "open #3", "press #12", "press #12 40 7", "menu #4", 'press button "Save"',
    'type #7 "text"', 'type "text"', 'type field "Name" "text"', "key cmd+shift+g", "key enter", "key a", "key down x5",
    'key enter on button "Save"', "scroll down", "scroll down x12", "scroll #9", "drag #1 #2", "drag #1 -30 +4", "drag #1 5 6 70 80",
    "back", "forward", "tab new", "window left", "select all", 'select_text "words"', 'select_text #2 "words"',
    "copy", "copy #4", 'copy "words"', "copy_page", "paste", "paste #4", 'save "~/Documents/a.txt"', "focus #8",
    'run "skill" "value" "other"', 'again "a" "b" "c" "d"', "read", "look", "wait", "look #3", "look #3 40 7", "look #3 40 7 90 80", 'wait "it ends"', "wait 0.8", "wait 12",
    "wait #3 350 729", 'wait words "parcel" "is delivered"', 'wait gone "Loading"', 'wait enabled "Send"',
    "steer #3 350 729", "steer #3 350 729 40 7", "place #3 350 1", "aim #3 350 700 410 120", "place #3 350 1 410 0",
    "hit #3 350 700", "hit #3 350 700 green", "hit #3 350 700 0 90 800 600 times 30",
    'rename "~/a.txt" "b.txt"', 'move_file "~/a.txt" "~/Desktop"', 'copy_file "~/a.txt" "~/Desktop"',
    'make_folder "~/Trips"', 'trash "~/a.txt"', 'list_folder "~/Downloads"',
    'remember "left is open"', "long", "done", "erase",
    'answer "Listo."', 'draw circle #3 "1"', 'draw arrow #3 4 5 "aquí"', "draw box #3", 'note "x"', 'note #2 "x"',
)
TEXTS = ("ñandú, ¿qué tal?", "日本語のテキスト", "Привет", "مرحبا", "emoji \U0001f3b8", r"she said \"no\"",
         r"one\ntwo\tthree", r"C:\\temp", "press #3", "<b>{'a': [1]}</b>")


@pytest.mark.parametrize("line", LINES)
def test_a_line_the_planner_may_write_is_allowed_and_understood(line: str) -> None:
    assert PLAIN.fullmatch(line)
    assert parse_line(line) is not None


def test_every_verb_a_planner_may_use_is_in_the_grammar() -> None:
    assert set(ARGUMENTS) == set(VERBS) - {"confirm"}
    assert {line.split()[0] for line in LINES} == set(ARGUMENTS)


@pytest.mark.parametrize("text", TEXTS)
def test_the_quoted_text_can_be_in_any_language(text: str) -> None:
    line = f'type #7 "{text}"'

    assert PLAIN.fullmatch(line)
    assert parse_line(line) is not None


@pytest.mark.parametrize("reply", [
    "", "I will press it.", '{"name": "press"}', "<press>#12</press>", "press #12 done", "press", "key combo",
    "confirm", "press #123456", "key down x0", "scroll #9 x3", '```\npress #12\n```', 'type #7 "a\nb"', "#1\n#2",
])
def test_nothing_else_is_allowed(reply: str) -> None:
    assert not PLAIN.fullmatch(reply)


def test_a_reply_may_hold_several_lines() -> None:
    assert PLAIN.fullmatch('type #7 "a"\nkey enter\ndone\n')


def test_the_lines_come_inside_what_the_model_writes_around_an_answer() -> None:
    assert FRAMED.fullmatch("<|model|><|text|>press #2")
    assert not FRAMED.fullmatch("press #2")
    assert not FRAMED.fullmatch("<|model|>press<|call|>{}")


def test_a_thought_is_free_until_the_mark_that_closes_it() -> None:
    thought = '1 < 2, so <b>"row"</b>\nis it'

    assert FRAMED.fullmatch(f"<|model|><|thought|>{thought}<|end|><|model|><|text|>press #2")
    assert not FRAMED.fullmatch(f"<|model|><|thought|>{thought}<|end|><|model|>press<|call|>")
    assert not FRAMED.fullmatch(f"<|model|><|thought|>{thought}")


def test_a_verb_can_be_left_out_of_a_reply() -> None:
    blind = compiled(reply_grammar(ReplyFrame(), left_out=("look",)))

    assert blind.fullmatch("read") and not blind.fullmatch("look")
