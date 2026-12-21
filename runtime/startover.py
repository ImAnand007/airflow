from __future__ import annotations

from collections.abc import Iterator

from .actions import Action

ENDS_A_PART = frozenset(("open_app", "look", "read", "wait", "answer", "done"))
LEAVES_CONTENT = frozenset(("type", "paste", "save", "run"))


def told_once(plan: Iterator[Action]) -> Iterator[Action]:
    """The lines of a reply, without the part that goes back to an app only to do there the same again.

    A model that starts its plan over in one reply would make every folder and note twice.
    """
    parts: list[list[str]] = []
    held: list[Action] = []
    for action in plan:
        if action.verb in ENDS_A_PART:
            yield from _kept(held, parts)
            held = []
            parts.append([])

        parts[-1:] = [[*(parts[-1] if parts else []), action.line()]]
        held.append(action)
        if not any(earlier[:len(parts[-1])] == parts[-1] for earlier in parts[:-1]):
            yield from held
            held = []

    yield from _kept(held, parts)


def _kept(held: list[Action], parts: list[list[str]]) -> list[Action]:
    """The lines held back, none when they are all of an earlier part and leave something behind."""
    is_again = bool(held) and parts[-1] in parts[:-1] and any(action.verb in LEAVES_CONTENT for action in held)

    return [] if is_again else held
