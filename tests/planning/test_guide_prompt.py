from __future__ import annotations

import os

from runtime import prompt
from runtime.lang import ROOT

GUIDE_PROMPT = os.path.join(ROOT, "data", "prompts", "guide.txt")


def _load() -> str:
    info = os.stat(GUIDE_PROMPT)

    return prompt._read_prompt_file(GUIDE_PROMPT, (info.st_ino, info.st_mtime_ns, info.st_size))


def test_the_guide_prompt_loads_through_the_prompt_loader() -> None:
    text = _load()

    assert text
    assert 'answer "text"' in text
    assert 'draw circle #N "label"' in text


def test_the_guide_prompt_answers_points_and_ends_with_done() -> None:
    text = _load()

    assert "in the user's language" in text
    assert "one to three words" in text
    assert "One step at a time" in text
    assert "End with done" in text


def test_the_guide_prompt_forbids_every_acting_line() -> None:
    text = _load()

    assert "You never act" in text
    assert "refused" in text
    assert "No press, type, key, open, scroll, drag, paste" in text
