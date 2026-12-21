from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace

from ..actions import Action, parse_line
from .limits import MAX_TEXT_CHARACTERS

PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
STATES = ("on", "off")


def read_action(raw: object) -> Action:
    """A stored action line, refusing one that names its element by the number it had on an old screen."""
    action = parse_line(_storable(raw))
    if action is None or action.target is not None:
        raise ValueError("a stored line is an action that names its control")

    return replace(action, raw="")


def read_control(raw: object) -> str:
    """A control described by its kind and quoted label: `button "Save"`."""
    return read_action(f"press {raw}").line().removeprefix("press ")


def read_expected(raw: object) -> str:
    """A control a skill expects, with the state it expects it in when it holds one: `checkbox "Bold" on`."""
    control, state = split_state(_storable(raw).strip())

    return f"{read_control(control)} {state}".strip()


def split_state(expected: str) -> tuple[str, str]:
    """The control of an expected entry, and its state or ""."""
    control, _, state = expected.rpartition(" ")

    return (control, state) if state in STATES and control.endswith('"') else (expected, "")


def fill(action: Action, values: Mapping[str, str]) -> Action:
    """The line with every value in its `{place}`."""
    return replace(action, text=action.text and fill_text(action.text, values), label=fill_text(action.label, values),
                   arguments=tuple(fill_text(argument, values) for argument in action.arguments), raw="")


def fill_text(text: str, values: Mapping[str, str]) -> str:
    """A text with every value in its `{place}`, in one pass: a value that holds braces is only text."""
    return PLACEHOLDER.sub(lambda place: values.get(place[1], place[0]), text)


def read_parameter(raw: object) -> str:
    """The name of a parameter, one word."""
    name = read_text(raw)
    if not name.isidentifier():
        raise ValueError("a parameter is one word")

    return name


def read_text(raw: object) -> str:
    """One line of text within the limit."""
    text = _storable(raw).strip()
    if len(text) > MAX_TEXT_CHARACTERS or len(text.splitlines()) > 1:
        raise ValueError(f"a text is one line of at most {MAX_TEXT_CHARACTERS} characters")

    return text


def read_name(raw: object) -> str:
    """One line of text that is not empty."""
    text = read_text(raw)
    if not text:
        raise ValueError("a name is missing")

    return text


def read_count(fields: dict[object, object], name: str) -> int:
    """A whole number of the entry, 0 when it is not there."""
    count = fields.get(name, 0)
    if type(count) is not int or count < 0:
        raise ValueError(f"{name} is a whole number")

    return count


def read_fields(raw: object, allowed: set[str]) -> dict[object, object]:
    """The fields of an entry that are not blank, refusing an unknown one: a typo would be lost in silence."""
    if not isinstance(raw, dict) or not raw.keys() <= allowed:
        raise ValueError(f"expected only these fields: {', '.join(sorted(allowed))}")

    return {name: content for name, content in raw.items() if content is not None}


def read_list(fields: dict[object, object], name: str) -> list[object]:
    """A list of the entry, empty when it is not there."""
    entries = fields.get(name) or []
    if not isinstance(entries, list):
        raise ValueError(f"{name} is a list")

    return entries


def read_pairs(fields: dict[object, object], name: str) -> list[tuple[object, object]]:
    """The named entries of a section, empty when it is not there."""
    entries = fields.get(name) or {}
    if not isinstance(entries, dict):
        raise ValueError(f"{name} holds named entries")

    return list(entries.items())


def require_declared(texts: Iterable[str], declared: set[str]) -> None:
    """Refuse a `{placeholder}` that nothing gives a value to."""
    if not {name for text in texts for name in PLACEHOLDER.findall(text)} <= declared:
        raise ValueError("a placeholder has no parameter behind it")


def _storable(raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError("expected a text")
    raw.encode("utf-8")              # half of a cut emoji cannot be written, and would make the whole file unreadable

    return raw
