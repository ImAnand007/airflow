from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace

from ..actions import Action
from ..lang import fold
from .controls import CONTENT_KINDS
from .privacy import is_content
from .schema import Skill

# What the text of each verb is called when no field gives it a name. Other verbs hold no content in their text.
TEXT_NAMES = {"copy": "text", "open_path": "path", "open_url": "address", "save": "path", "select_text": "text",
              "type": "text"}
FIELD_KINDS = frozenset(("textfield", "searchfield", "combobox", "textarea"))
MAX_NAME_CHARACTERS = 24

_NAME_PART = re.compile(r"[a-z0-9]+")
_PLACE = re.compile(r"\{\w+\}")
_QUOTED = re.compile(r"""[“"«„‘]([^“”"«»„‘’]+)[”"»“’]""")


def contents(action: Action, said: Collection[str] = ()) -> Iterator[tuple[str, str]]:
    """The parts of a line that belong to the user, each with a name for the parameter that replaces it.

    Args:
        action: A line that names its control.
        said: The names of controls that the user said as values.
    """
    if name := _quoted(action, said):
        yield name, action.kind
    elif is_named_by_content(action) or action.label in said:
        yield action.label, action.kind
    if action.verb in TEXT_NAMES and action.text:
        yield action.text, _name_of_field(action) or TEXT_NAMES[action.verb]


def named_values(actions: Iterable[Action], said: Collection[str] = ()) -> dict[str, str]:
    """The parameter that stands for each value of these lines, in the order they were first used.

    A control named after a value but for its case or accents (`Coldplay` for a typed `coldplay`) is that value.
    """
    names: dict[str, str] = {}
    for action in actions:
        for value, name in contents(action, said):
            twins = (known for known in names if value == action.label and fold(known) == fold(value))
            if value not in names:
                names[value] = names.get(next(twins, "")) or unused(name, names.values())

    return names


def unused(name: str, taken: Collection[str]) -> str:
    """The name, numbered when it is already taken."""
    chosen, number = name, 1
    while chosen in taken:
        number += 1
        chosen = f"{name}_{number}"

    return chosen


def quoted(label: str) -> str:
    """The name that a control quotes in its own, `report.txt` of `Compress “report.txt”`, or nothing."""
    found = _QUOTED.findall(label)

    return found[0] if len(found) == 1 else ""


def generalized(action: Action, names: Mapping[str, str]) -> Action:
    """The line with a `{parameter}` in place of every value of the user."""
    is_value = action.label in names and (is_named_by_content(action) or action.kind not in FIELD_KINDS)
    label = placeholder(names[action.label]) if is_value else action.label
    if name := _quoted(action, names):
        label = action.label.replace(name, placeholder(names[name])) if name in names else label
    has_content = action.verb in TEXT_NAMES and action.text

    return replace(action, label=label, text=placeholder(names[action.text]) if has_content else action.text, raw="")


def as_effect(action: Action) -> Action:
    """The line under which an app keeps what this one brings up, whatever a skill calls its parameters."""
    return generalized(action, named_values([action]))


def arguments_for(skill: Skill, actions: Sequence[Action | None]) -> tuple[str, ...] | None:
    """The values with which a skill is exactly these lines, or None when it is not."""
    if len(actions) != len(skill.steps) or None in actions:
        return None

    pairs = (pair for step, action in zip(skill.steps, actions, strict=True) for pair in _compared(step, action))
    places = {placeholder(name) for name in skill.parameters}
    values: dict[object, object] = {}
    for written, done, is_name in pairs:
        wanted = values.setdefault(written, done) if written in places else written
        if wanted != done and not (is_name and fold(str(wanted)) == fold(str(done))):
            return None

    is_complete = len(values) == len(places)
    return tuple(str(values[placeholder(name)]) for name in skill.parameters) if is_complete else None


def names_in(skill: Skill, arguments: Sequence[str], names: Mapping[str, str]) -> dict[str, str] | None:
    """The parameter of the skill behind each named value, or None unless its arguments are just those values."""
    places = {names.get(value): name for value, name in zip(arguments, skill.parameters, strict=True)}
    if places.keys() != set(names.values()):
        return None

    return {value: places[name] for value, name in names.items()}


def is_named_by_content(action: Action) -> bool:
    """Whether the control of a line is named after something of the user and not by its app."""
    return action.kind in CONTENT_KINDS or is_content(action.label)


def placeholder(name: str) -> str:
    """The place of a parameter in a stored line."""
    return "{" + name + "}"


def _quoted(action: Action, said: Collection[str]) -> str:
    """The value of the user that a control of the app quotes in its name, or nothing."""
    name = "" if action.kind in CONTENT_KINDS else quoted(action.label)

    return name if name in said or is_content(name) or _PLACE.fullmatch(name) else ""


def _compared(step: Action, action: Action) -> Iterator[tuple[object, object, bool]]:
    name, done = quoted(step.label), quoted(action.label)
    if done and _PLACE.fullmatch(name):
        yield name, done, True
        yield step.label.replace(name, ""), action.label.replace(done, ""), False
    else:
        yield step.label, action.label, True
    yield step.text, action.text, False
    yield _shape(step), _shape(action), False


def _shape(action: Action) -> Action:
    return replace(action, label="", text=None, raw="")


def _name_of_field(action: Action) -> str:
    """The name of the field a text goes to, as an identifier, or nothing when it does not make a short one."""
    if not action.kind or is_named_by_content(action):
        return ""
    name = "_".join(_NAME_PART.findall(fold(action.label)))

    return name if name[:1].isalpha() and len(name) <= MAX_NAME_CHARACTERS else ""
