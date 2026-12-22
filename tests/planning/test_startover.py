from __future__ import annotations

import pytest

from runtime.actions import parse
from runtime.startover import told_once

FOLDER = 'open_app "Files"\nkey cmd+shift+n\ntype "Trip"\nkey enter'
NOTE = 'open_app "Notes"\nrun "create note" "Trip"'


def _told(reply: str) -> str:
    return "\n".join(action.line() for action in told_once(iter(parse(reply))))


@pytest.mark.parametrize("ending", ["", "\nlook", "\ndone", '\nopen_app "Settings"\npress #2'])
def test_a_reply_that_starts_over_does_each_part_once(ending: str) -> None:
    assert _told(f"{FOLDER}\n{NOTE}\n{FOLDER}\n{NOTE}{ending}") == f"{FOLDER}\n{NOTE}{ending}"


@pytest.mark.parametrize("reply", [
    f'{NOTE}\nopen_app "Notes"\nrun "create note" "Other trip"',
    f'{NOTE}\nopen_app "Notes"',
    f'{FOLDER}\n{NOTE}\nopen_app "Files"\nkey cmd+shift+n\ntype "Trip"',
    'open_app "Player"\nkey space\nopen_app "Notes"\nopen_app "Player"\nkey space',
    'open_app "Notes"\nkey cmd+n\ntype "Trip"\nopen_app "Editor"\nkey cmd+n\ntype "Trip"',
    'open_app "Notes"\ntype "- "\npaste\nopen_app "Page"\nkey cmd+c\nopen_app "Notes"\ntype "- "\npaste',
    "key left\nkey up\nkey left\nkey up",
    'type "ha"\nkey enter\ntype "ha"\nkey enter',
])
def test_a_reply_that_does_something_else_keeps_every_line(reply: str) -> None:
    assert _told(reply) == reply


def test_the_first_lines_are_not_held_back() -> None:
    plan = told_once(iter(parse(FOLDER)))

    assert next(plan).line() == 'open_app "Files"'
