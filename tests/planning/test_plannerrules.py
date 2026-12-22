"""The planner is told to finish the writing before it answers, to write what is already decided and stop at
what it has not seen, to change route rather than repeat a line that failed twice, and to take the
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


def test_after_a_menu_line_only_an_item_that_is_surely_in_it_is_named() -> None:
    text = _text()

    assert 'After a menu line, only press menuitem "Name" may follow, if surely there' in text
    assert "Else stop: items appear next turn" in text


def test_a_reply_holds_what_is_decided_and_ends_at_what_was_not_seen() -> None:
    text = _text()

    assert "First write each line already decided, up to six" in text
    assert "giving controls that surely come up by kind and name" in text
    assert "Then stop at the first needing something unseen" in text


def test_a_line_that_failed_twice_is_not_sent_a_third_time() -> None:
    text = _text()

    assert "After the same failure twice, never send the line a third time" in text
    assert "the menu bar, the keyboard, another control" in text


def test_seeking_a_named_section_prefers_a_jump_or_find_before_incremental_steps() -> None:
    text = _text()

    assert "For comments or another section" in text
    assert "prefer a visible jump or in-page find" in text
    assert "Else scroll one step per read while progressing" in text
    assert "Avoid reversals and top/bottom jumps for small fixes" in text


def test_adding_a_title_above_existing_text_preserves_the_body() -> None:
    text = _text()

    assert "For a title above existing text" in text
    assert "verify focus and caret at start before typing" in text
    assert "Use Enter only for a known line break, never to send" in text
    assert "Check title and body on separate lines" in text
    assert "keep old body, even one line styled as a title" in text


def test_replacing_a_heading_selects_only_the_heading() -> None:
    assert "Replace only a selected heading" in _text()


def test_the_planner_prompt_fits_its_size_budget() -> None:
    assert len(_text().encode("utf-8")) <= 8192


def test_the_planner_is_told_how_a_text_breaks_a_line_and_moves_through_a_table() -> None:
    assert r"in a text \n ends a line or cell, \t goes to the next" in _text()


def test_a_slider_a_stepper_and_a_date_take_their_value_in_one_line() -> None:
    assert 'type #N "30"  set slider, stepper or date #N, written the way it is listed' in _text()
