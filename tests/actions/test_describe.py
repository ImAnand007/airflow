"""What a client shows for an action: one sentence from the language pack, and the detail under
a question. Words come from data/lang, so both languages must say the same verbs."""
from __future__ import annotations

import pytest

from runtime.actions import VERBS, parse_line
from runtime.describe import confirmation_detail, description, line_description
from runtime.safety import Risk


@pytest.mark.parametrize("code", ["es", "en"])
def test_every_verb_has_a_sentence_in_both_languages(code):
    for verb in VERBS:
        line = {
            "open_app": 'open_app "Notes"',
            "press": "press #1",
            "type": 'type "hola"',
            "key": "key cmd+l",
            "open_url": 'open_url "https://www.wikipedia.org"',
            "open_path": 'open_path "/Applications"',
            "save": 'save "~/Documents/nota.txt"',
            "draw": "draw circle #1",
            "note": 'note "hola"',
            "erase": "erase",
            "scroll": "scroll down",
            "drag": "drag #1 #2",
            "copy": "copy",
            "copy_page": "copy_page",
            "paste": "paste",
            "select": "select all",
            "back": "back",
            "forward": "forward",
            "tab": "tab next",
            "focus": "focus #1",
            "read": "read",
            "look": "look",
            "long": "long",
            "answer": 'answer "hola"',
            "open": "open #1",
            "confirm": 'confirm "hola"',
            "done": "done",
            "wait": "wait",
            "menu": "menu #1",
            "select_text": 'select_text "hola"',
            "window": "window left",
            "run": 'run "nueva nota"',
            "again": 'again "leche" "pan"',
            "rename": 'rename "~/Documents/a.txt" "b.txt"',
            "move_file": 'move_file "~/Documents/a.txt" "~/Desktop"',
            "copy_file": 'copy_file "~/Documents/a.txt" "~/Desktop"',
            "make_folder": 'make_folder "~/Documents/Trips"',
            "trash": 'trash "~/Documents/a.txt"',
            "list_folder": 'list_folder "~/Documents"',
            "steer": "steer #1 40 50",
            "place": "place #1 40 2",
            "aim": "aim #1 40 50 60 10",
            "hit": "hit #1 40 50 green times 3",
            "remember": 'remember "left is open"',
        }[verb]
        action = parse_line(line)

        assert description(action, code, "Enviar") is not None


def test_a_press_names_the_control_and_a_text_that_was_typed_is_never_shown():
    assert description(parse_line("press #1"), "es", "Enviar") == "Apretando «Enviar»"
    typed = description(parse_line('type #1 "mi clave"'), "en", "Contraseña")

    assert typed == "Typing" and "mi clave" not in typed


def test_an_element_without_a_label_has_no_press_sentence():
    assert description(parse_line("press #1"), "en", "") is None


def test_opening_a_page_names_its_host_without_www():
    assert description(parse_line('open_url "https://www.wikipedia.org/x"'), "en") == "Opening wikipedia.org"
    assert line_description('open_url "https://www.wikipedia.org/x"', "es") == "Abriendo wikipedia.org"


def test_the_detail_under_a_question_names_the_control_and_the_app():
    risk = Risk("send", "Enviar", app="Mail")

    assert confirmation_detail(risk, "es") == "Enviar en Mail"
    assert confirmation_detail(risk, "en") == "Enviar in Mail"
    assert confirmation_detail(Risk("send", "", app="Mail"), "en") == "Mail"
    assert confirmation_detail(Risk("send", ""), "en") is None
