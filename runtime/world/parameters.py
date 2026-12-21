from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import replace

from ..actions import Action, parse_line
from ..actiontext import escape
from ..grounding import words
from ..lang import fold
from .controls import CONTENT_KINDS
from .limits import MAX_CONTROLS
from .schema import Skill

# What the text of each verb is called when no field gives it a name. Other verbs hold no content in their text.
TEXT_NAMES = {"copy": "text", "open_path": "path", "open_url": "address", "save": "path", "select_text": "text",
              "type": "text"}
MAX_NAME_CHARACTERS = 24

PERSONAL = re.compile(r"@|\d(?:[\s.-]?\d){5,}")      # an email, or a telephone, card or account number

_NAME_PART = re.compile(r"[a-z0-9]+")


def contents(action: Action) -> Iterator[tuple[str, str]]:
    """The parts of a line that belong to the user, each with a name for the parameter that replaces it."""
    if action.kind in CONTENT_KINDS:
        yield action.label, action.kind
    if action.verb in TEXT_NAMES and action.text:
        yield action.text, _name_of_field(action) or TEXT_NAMES[action.verb]


def named_values(actions: Iterable[Action]) -> dict[str, str]:
    """The parameter that stands for each value of these lines, in the order they were first used."""
    names: dict[str, str] = {}
    for action in actions:
        for value, name in contents(action):
            if value not in names:
                names[value] = unused(name, names.values())

    return names


def unused(name: str, taken: Collection[str]) -> str:
    """The name, numbered when it is already taken."""
    chosen, number = name, 1
    while chosen in taken:
        number += 1
        chosen = f"{name}_{number}"

    return chosen


def generalized(action: Action, names: dict[str, str]) -> Action:
    """The line with a `{parameter}` in place of every value of the user."""
    label = _placeholder(names[action.label]) if action.kind in CONTENT_KINDS else action.label
    has_content = action.verb in TEXT_NAMES and action.text

    return replace(action, label=label, text=_placeholder(names[action.text]) if has_content else action.text, raw="")


def expected(controls: Iterable[str], names: dict[str, str], private: Collection[str]) -> tuple[str, ...]:
    """The controls that show a skill worked: its own controls, and content only where it is a parameter.

    Args:
        controls: What appeared after the last step, each as its kind and quoted label.
        names: The parameter that stands for each value of the skill.
        private: Every value of the user in the task.
    """
    by_label = {words(value): name for value, name in names.items() if words(value)}
    kept: list[str] = []
    for control in controls:
        shown = parse_line(f"press {control}")
        name = by_label.get(words(shown.label))
        if name is not None:
            kept.append(f'{shown.kind} "{escape(_placeholder(name))}"')
        elif shown.kind not in CONTENT_KINDS and not mentions(shown.label, private):
            kept.append(control)

    return tuple(dict.fromkeys(kept))[:MAX_CONTROLS]


def arguments_for(skill: Skill, actions: tuple[Action | None, ...]) -> tuple[str, ...] | None:
    """The values with which a skill is exactly these lines, or None when it is not."""
    if len(actions) != len(skill.steps) or None in actions:
        return None

    pairs = [pair for step, action in zip(skill.steps, actions, strict=True) for pair in _compared(step, action)]
    places = {_placeholder(name) for name in skill.parameters}
    values = {written: done for written, done in pairs if written in places}
    if any(values.get(written, written) != done for written, done in pairs) or len(values) < len(places):
        return None

    return tuple(values[_placeholder(name)] for name in skill.parameters)


def mentions(label: str, private: Iterable[str]) -> bool:
    """Whether a label repeats a value of the user or part of one, holds personal data or looks like a placeholder."""
    if "{" in label or PERSONAL.search(label):
        return True
    shown, said = words(label), [words(value) for value in private]
    is_part = " " in shown and any(shown in value for value in said)

    return is_part or any(f" {value} " in f" {shown} " for value in said if value)


def _compared(step: Action, action: Action) -> Iterator[tuple[object, object]]:
    yield step.label, action.label
    yield step.text, action.text
    yield _shape(step), _shape(action)


def _shape(action: Action) -> Action:
    return replace(action, label="", text=None, raw="")


def _placeholder(name: str) -> str:
    return "{" + name + "}"


def _name_of_field(action: Action) -> str:
    """The name of the field a text goes to, as an identifier, or nothing when it does not make a short one."""
    if not action.kind or action.kind in CONTENT_KINDS:
        return ""
    name = "_".join(_NAME_PART.findall(fold(action.label)))

    return name if name[:1].isalpha() and len(name) <= MAX_NAME_CHARACTERS else ""
