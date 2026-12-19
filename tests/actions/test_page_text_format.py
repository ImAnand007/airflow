from __future__ import annotations

import pytest

from runtime import page_text_format


def test_headings_lose_their_marker():
    text = "# Title\n## Subtitle\n###### Deep"

    assert page_text_format.format_page_text(text) == "Title\nSubtitle\nDeep"


def test_a_seventh_hash_is_not_a_heading():
    assert page_text_format.format_page_text("####### Still text") == "####### Still text"


def test_repeated_spaces_and_tabs_collapse_to_one_space():
    assert page_text_format.format_page_text("a  b\t\tc   d") == "a b c d"


def test_spaces_before_punctuation_are_removed():
    text = "Hola  , mundo ; así : bien )"

    assert page_text_format.format_page_text(text) == "Hola, mundo; así: bien)"


def test_trailing_spaces_are_removed_from_every_line():
    text = "first  \nsecond\t\t"

    assert page_text_format.format_page_text(text) == "first\nsecond"


def test_brackets_around_link_text_are_removed():
    assert page_text_format.format_page_text("See [the docs] for more.") == "See the docs for more."


def test_inline_reference_marks_are_removed():
    text = "Read[1] note and more[[2]]."

    assert page_text_format.format_page_text(text) == "Read note and more."


def test_lines_that_are_only_reference_marks_are_skipped():
    text = "[1]\n[[2]]\n [3] [4] \nBody"

    assert page_text_format.format_page_text(text) == "Body"


def test_edit_link_lines_are_skipped_in_both_languages():
    text = "Title\n[edit]\nBody\n  [editar]  "

    assert page_text_format.format_page_text(text) == "Title\nBody"


def test_explicit_edit_link_lines_replace_the_language_data():
    text = "Title\n[edit]\n[editar]"

    assert page_text_format.format_page_text(text, edit_link_lines=("[edit]",)) == "Title\neditar"


@pytest.mark.parametrize("text", ["", "\n \n\t\n", "[1]\n[[2]]\n[edit]\n[editar]"])
def test_empty_page_text_stays_empty(text: str):
    assert page_text_format.format_page_text(text) == ""
