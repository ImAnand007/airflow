from __future__ import annotations

import pytest

from runtime.actions import ParseError, parse_line


@pytest.mark.parametrize("line", ["wait", 'wait "Samir declines the request"', r'wait "it says \"ready\""'])
def test_a_wait_may_say_what_it_waits_for(line: str) -> None:
    action = parse_line(line)

    assert action is not None and action.verb == "wait" and action.line() == line


@pytest.mark.parametrize("line", ["wait #3", "wait until it ends", 'done "all"'])
def test_no_other_word_follows_a_wait(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)
