from __future__ import annotations

import pytest

from runtime.actions import ParseError
from runtime.realtime import lines, settings
from runtime.realtime.resolver import Found


def resolving(found: Found | None):
    return lambda description: found


def test_a_description_is_rewritten_to_an_element_id() -> None:
    action = lines.parse('press @"search field"', resolving(Found(1)), lambda token: None)

    assert action is not None
    assert action.line() == "press #1"


def test_a_reference_token_is_rewritten() -> None:
    action = lines.parse("press @t1", lambda description: None, resolving(Found(2)))

    assert action is not None
    assert action.line() == "press #2"


def test_a_picture_point_is_rewritten_to_a_point_inside_the_element() -> None:
    action = lines.parse('press @"the icon"', resolving(Found(7, (12, 12))), lambda token: None)

    assert action is not None
    assert action.line() == "press #7 12 12"


def test_an_unknown_verb_is_rejected() -> None:
    with pytest.raises(ParseError):
        lines.parse("frobnicate #1", resolving(Found(1)), lambda token: None)


def test_an_unresolved_reference_is_rejected() -> None:
    with pytest.raises(lines.ReferenceError):
        lines.parse('press @"nothing here"', lambda description: None, lambda token: None)


def test_a_call_carries_at_most_the_named_number_of_lines() -> None:
    assert len(lines.within_limit(["press #1"] * 40)) == settings.maximum_lines_per_call()
