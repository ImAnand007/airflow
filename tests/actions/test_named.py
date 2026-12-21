from __future__ import annotations

import pytest

from runtime.actions import ParseError, parse_line

LINES = ('press button "Save"', 'open row "Taxes"', 'type textfield "Name" "a \\"b\\" c"', 'key enter on searchfield "Search"',
         'run "new note" "first value" "second"', 'run "new note"',
         'again "Milk" "Eggs"', 'again "a.txt" "c.txt" "\\"b\\"" "d"')


@pytest.mark.parametrize("line", LINES)
def test_a_line_that_finds_its_own_control_round_trips(line):
    action = parse_line(line)

    assert action.finds_itself
    assert action.target is None
    assert action.line() == line


@pytest.mark.parametrize("line", ["press #3", 'type "hola"', "key cmd+n", 'open_app "Notes"', "done"])
def test_a_line_on_the_current_screen_does_not_find_itself(line):
    action = parse_line(line)

    assert not action.finds_itself
    assert action.line() == line


@pytest.mark.parametrize("line", ["press button", 'press button ""', 'press button "a" "b"', 'type textfield "a"', "run",
                                  "run note", 'run #3 "note"', "again", "again Milk Eggs",
                                  'again "Milk"', 'again "Milk" " "', 'again #3 "Milk" "Eggs"'])
def test_a_malformed_named_line_is_refused(line):
    with pytest.raises(ParseError):
        parse_line(line)
