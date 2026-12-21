"""The planner is told to finish the writing before it answers, to stop after it opens a menu so
the items can be read, to change route rather than repeat a line that failed twice, and to take the
words itself when a bare copy took nothing."""
from __future__ import annotations

import os

from runtime.lang import ROOT

PLANNER_PROMPT = os.path.join(ROOT, "data", "prompts", "planner.txt")


def _text() -> str:
    with open(PLANNER_PROMPT, encoding="utf-8") as stream:
        return stream.read()


def test_a_bare_copy_that_took_nothing_is_retried_with_the_words_written_out() -> None:
    text = _text()

    assert "A copy that failed took nothing" in text
    assert 'take the words with copy "the words as they are on screen"' in text
    assert "before going to the destination" in text


def test_an_answer_does_not_finish_a_request_that_also_asks_to_write() -> None:
    text = _text()

    assert "An answer does not finish a request that also asked to write, paste or save something" in text
    assert "do the writing in the place the request names" in text


def test_the_planner_stops_after_a_menu_line_until_the_items_are_read() -> None:
    assert "After a menu line, stop the reply" in _text()


def test_a_line_that_failed_twice_is_not_sent_a_third_time() -> None:
    text = _text()

    assert "fails twice with the same result, do not send it a third time" in text
    assert "the menu bar, the keyboard, another control" in text
