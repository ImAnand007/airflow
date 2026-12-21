from __future__ import annotations

import json

import pytest

from runtime.actions import DIRECTIONS
from tools.debug.summary import project

HOSTILE = "PRIVATE_SECRET_MARKER"


def _first_action(entry: dict[str, object]) -> dict[str, object]:
    projected = project("session", {"time": 1.0, "actions": [entry]})
    return projected["actions"][0]


@pytest.mark.parametrize("direction", DIRECTIONS)
def test_session_projects_direction_only_for_canonical_scroll_lines(direction: str) -> None:
    derived = _first_action({"line": f"scroll {direction}", "status": "done"})
    explicit = _first_action({"verb": "scroll", "line": f"scroll {direction}", "status": "done"})

    assert derived == {"status": "done", "verb": "scroll", "direction": direction}
    assert explicit == {"status": "done", "verb": "scroll", "direction": direction}


@pytest.mark.parametrize("line", [
    "scroll #12",
    "scroll down extra",
    "scroll  down",
    " scroll down",
    "scroll down ",
    "scroll down\n",
    "SCROLL DOWN",
    "scroll diagonal",
    f"scroll down {HOSTILE}",
    f'scroll down "{HOSTILE}"',
    "scroll up" + " " * 300,
    HOSTILE,
])
def test_session_rejects_noncanonical_scroll_lines_without_echoing_text(line: str) -> None:
    projected = _first_action({"verb": "scroll", "line": line, "status": "done"})

    assert projected == {"status": "done", "verb": "scroll"}
    assert HOSTILE not in json.dumps(projected)


def test_session_requires_scroll_verb_for_projected_direction() -> None:
    pressed = _first_action({"verb": "press", "line": "scroll down", "status": "done"})
    derived = _first_action({"verb": HOSTILE, "line": "scroll up", "status": "done"})
    mismatch = _first_action({"verb": "scroll", "line": "press down", "status": "done"})

    assert pressed == {"status": "done", "verb": "press"}
    assert derived == {"status": "done", "verb": "scroll", "direction": "up"}
    assert mismatch == {"status": "done", "verb": "scroll"}


def test_session_ignores_forged_direction_field_and_non_string_line() -> None:
    forged = _first_action({
        "verb": "scroll", "line": f"scroll #12 {HOSTILE}", "direction": "down",
        "args": HOSTILE, "target": "#1", "status": "done",
    })
    missing_line = _first_action({"verb": "scroll", "direction": "down", "status": "done"})

    assert forged == {"status": "done", "verb": "scroll"}
    assert missing_line == {"status": "done", "verb": "scroll"}
    assert HOSTILE not in json.dumps(forged)
