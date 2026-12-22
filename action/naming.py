from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from runtime.actions import Action
from runtime.drawndocument import is_drawn_work
from runtime.relevance.tokens import is_said, words
from runtime.snapshot import Element, Snapshot
from runtime.world.phrasing import naming_words, phrases, spoken

MOST_UNSAID_WORDS = 1     # "add a comment" is the tool "Insert comment", and "add an image" is not "Create slide image"
# A name ends where its keys or its state start: "Bold (⌘B)", "Share. Private to me", "Zoom: 100%".
_NAME_END = re.compile(r"[(.…:]")


@dataclass(frozen=True)
class Command:
    text: str
    code: str


def leaves_out_words(command: Command, snapshot: Snapshot | None, actions: Iterable[Action]) -> bool:
    """Whether a command says something that no line answers for, with a window whose work is only drawn.

    The names of such a window are those of the tools around the work. "Change the title to Lima" is then about a title
    that is drawn, and not about the field that renames the file, which is only the nearest name.
    """
    if snapshot is None:
        return False

    aimed = [action for action in actions if action.target is not None or action.verb in ("type", "paste", "key")]

    return bool(aimed) and is_drawn_work(snapshot) and not all(_is_named(command, action, snapshot) for action in aimed)


def _is_named(command: Command, action: Action, snapshot: Snapshot) -> bool:
    uses_a_tool, asked = _parted(command)
    typed = words(action.text or "") if action.verb == "type" else ()
    said = [word for word in naming_words(asked, command.code) if word not in typed]
    telling = [word for word in said if not phrases(command.code, "fast", "tool_words").occurs_in((word,))]
    is_only_a_verb = len(telling) <= (0 if uses_a_tool else 1)
    element = snapshot.get(action.target) if action.target is not None else None
    if element is None or action.verb == "type" and element.focused:
        return is_only_a_verb

    unsaid = [word for word in naming_words(_name_of(element), command.code) if not is_said(word, said)]
    label = words(element.label)

    return all(is_said(word, label) for word in telling) and len(unsaid) <= (0 if is_only_a_verb else MOST_UNSAID_WORDS)


def _parted(command: Command) -> tuple[bool, tuple[str, ...]]:
    """Whether a command only says to use a tool, and its words without that and the courtesy before it.

    "Can you press share" says "share". What "delete the shape" says is all of it: the tool that draws a shape does not
    delete one, and a tool that deletes has it in its name.
    """
    said = tuple(word.folded for word in spoken(command.text))
    use, courtesy = phrases(command.code, "fast", "tool_verbs"), phrases(command.code, "world", "courtesy")
    place = 0
    while not (width := use.width_at(said, place)) and (skipped := courtesy.width_at(said, place)):
        place += skipped

    return bool(width), said[place + width:]


def _name_of(element: Element) -> tuple[str, ...]:
    return words(_NAME_END.split(element.label.rpartition(" > ")[2], maxsplit=1)[0])
