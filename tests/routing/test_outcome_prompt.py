"""The planner is told how to scroll a page and how to answer a request that wants a choice."""
from __future__ import annotations

import os

from runtime import prompt
from runtime.lang import ROOT

PLANNER_PROMPT = os.path.join(ROOT, "data", "prompts", "planner.txt")


def _load() -> str:
    info = os.stat(PLANNER_PROMPT)

    return prompt._read_prompt_file(PLANNER_PROMPT, (info.st_ino, info.st_mtime_ns, info.st_size))


def test_the_prompt_says_scrolling_sees_more_and_a_drag_never_moves_the_page() -> None:
    text = _load()

    assert "To see more of a page or a list, use scroll." in text
    assert "A drag moves or draws something and never moves the page." in text


def test_the_prompt_says_a_request_for_a_choice_is_answered_with_options() -> None:
    text = _load()

    assert "When the request is to find, choose or recommend something" in text
    assert "answer with a short list of specific options and what makes each one fit" in text
    assert "A page of results alone is not the answer." in text
