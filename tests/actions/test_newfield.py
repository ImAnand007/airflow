from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.chain import misses_a_new_field
from runtime.snapshot import Element, Snapshot

LETTER = Element(1, "AXTextArea", "textarea", "", focused=True, handle="letter")
SEARCH = Element(1, "AXTextField", "searchfield", "Find", focused=True, handle="search")
BEFORE = Snapshot({"pid": 1}, "Letter", [LETTER])
SEARCHING = Snapshot({"pid": 1}, "Letter", [SEARCH, replace(LETTER, id=2, focused=False)])


@pytest.mark.parametrize(("ran", "following", "fresh", "misses"), [
    ("key cmd+f", 'type #1 "Monday"', SEARCHING, True),
    ("key cmd+f", 'type "Monday"', SEARCHING, False),
    ("key cmd+f", "press #1", SEARCHING, False),
    ("key cmd+end", 'type #1 "Monday"', BEFORE, False),
    ("press #1", 'type #1 "Monday"', SEARCHING, False),
])
def test_a_text_does_not_go_to_the_document_once_a_key_opened_a_field_over_it(
        ran: str, following: str, fresh: Snapshot, misses: bool) -> None:
    assert misses_a_new_field(BEFORE, fresh, parse_line(ran), parse_line(following)) is misses
