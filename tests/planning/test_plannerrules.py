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


def test_seeking_a_named_section_prefers_a_jump_or_find_before_incremental_steps() -> None:
    text = _text()

    assert "Named section like comments" in text
    assert "prefer a visible jump or in-page find if available" in text
    assert "one incremental step per read in one direction" in text
    assert "never scroll top/bottom as a small fix" in text
    assert "oscillate or repeat a strategy" in text


def test_adding_a_title_above_a_multiline_body_preserves_the_body() -> None:
    text = _text()

    assert "Multiline editor, add title above body" in text
    assert "verify focus, caret to start (e.g. key cmd+up)" in text
    assert "type title, key enter" in text
    assert "verify separation and preserved body before done" in text


def test_replacing_a_heading_selects_only_the_heading() -> None:
    assert "Replace heading: select only it, never select all for a part" in _text()


def test_planner_instructions_do_not_teach_literal_backslash_n_as_newline() -> None:
    assert "\\n" not in _text()
