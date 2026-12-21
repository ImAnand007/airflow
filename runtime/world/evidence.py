from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence

from ..actions import Action, parse_line
from ..actiontext import escape
from ..grounding import words
from .fields import PLACEHOLDER, split_state
from .limits import MAX_CONTROLS
from .parameters import generalized, is_named_by_content, placeholder
from .privacy import mentions
from .schema import Performed


def expected(steps: Sequence[Performed], names: Mapping[str, str], private: Collection[str]) -> tuple[str, ...]:
    """What shows that these steps worked: the state they left their controls in, then what the last one brought up.

    A control of the app is kept as it is, and content only where it is a parameter.

    Args:
        steps: The steps, in order.
        names: The parameter that stands for each value of the skill.
        private: Every value of the user in the task.
    """
    states: dict[str, str] = {}
    for step in steps:
        if step.state:
            states[_control_of(generalized(step.action, names))] = step.state

    shown = (control for control in _shown(steps[-1].appeared, names, private) if control not in states)

    return tuple(dict.fromkeys([*(" ".join(held) for held in states.items()), *shown]))[:MAX_CONTROLS]


def is_opposite(expects: Iterable[str], seen: Iterable[str]) -> bool:
    """Whether a control was left in another state: a skill that turns something on is not the one that turns it off."""
    wanted = dict(split_state(entry) for entry in _goals(expects))

    return any(wanted.get(control, state) != state for control, state in map(split_state, _goals(seen)))


def owed(expects: Iterable[str], done: Iterable[Action]) -> set[str]:
    """What a skill cannot have worked without: a value of the caller, or a state that these steps did not leave."""
    left = {_control_of(step) for step in done}

    return {entry for entry in expects if PLACEHOLDER.search(entry)
            or split_state(entry)[1] and split_state(entry)[0] not in left}


def narrowed(expects: tuple[str, ...], seen: Collection[str]) -> tuple[str, ...]:
    """What a skill expects without the controls that did not come up when it worked again, and with every state
    it was seen to leave."""
    lasting = (entry for entry in expects if entry in seen or split_state(entry)[1] or PLACEHOLDER.search(entry))

    return tuple(dict.fromkeys([*_goals(seen), *lasting]))[:MAX_CONTROLS]


def _control_of(action: Action) -> str:
    return f'{action.kind} "{escape(action.label)}"'


def _goals(entries: Iterable[str]) -> list[str]:
    return [entry for entry in entries if split_state(entry)[1]]


def _shown(controls: Iterable[str], names: Mapping[str, str], private: Collection[str]) -> Iterator[str]:
    by_label = {words(value): name for value, name in names.items() if words(value)}
    for control in controls:
        shown = parse_line(f"press {control}")
        name = by_label.get(words(shown.label))
        if name is not None:
            yield f'{shown.kind} "{escape(placeholder(name))}"'
        elif not is_named_by_content(shown) and not mentions(shown.label, private):
            yield control
