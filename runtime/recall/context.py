from __future__ import annotations

import re
from dataclasses import dataclass

from . import access, operations, store
from .references import Reference, matching_reference
from .relevance import planner_matches
from .schema import Fact, Scope

FENCE_TAG = "recall_data"
MAX_NOTE_CHARACTERS = 600
_BROKEN_ENTITY = re.compile(r"&[A-Za-z]*$")


@dataclass(frozen=True)
class RecallRequest:
    """A task instruction, its exact app or global scope, and the caller's consent switch."""

    command: str
    scope: Scope
    is_enabled: bool = False
    path: str | None = None


def recall_note(request: RecallRequest) -> str:
    """The fenced note of facts the instruction explicitly asks to use, or "".

    Args:
        request: The instruction, the exact app bundle or global scope, whether this trusted
            planner caller allows saved facts, and an optional store path.

    Returns:
        A bounded fenced note when the caller is trusted, recall is enabled, the instruction
        carries an explicit memory reference and a full key matches; otherwise an empty string.
    """
    if not access.trusted() or not request.is_enabled or not isinstance(request.command, str):
        return ""
    if not isinstance(request.scope, Scope):
        return ""

    reference = matching_reference(request.command)
    if reference is None:
        return ""

    facts = _load_facts(request.path)
    if not facts:
        return ""

    matched = planner_matches(facts, request.command, request.scope)
    if not matched:
        return ""

    return _render_note(reference, matched)


def _load_facts(path: str | None) -> list[Fact]:
    try:
        return store.load(path)
    except (OSError, ValueError):
        return []


def _render_note(reference: Reference, facts: list[Fact]) -> str:
    header = f"{reference.lead}\n<{FENCE_TAG}>\n"
    footer = f"\n</{FENCE_TAG}>"
    budget = MAX_NOTE_CHARACTERS - len(header) - len(footer)
    if budget <= 0:
        return ""

    lines = [operations.render(fact) for fact in facts]
    body = _bounded_body(lines, budget)
    if not body:
        return ""

    return f"{header}{body}{footer}"


def _bounded_body(lines: list[str], limit: int) -> str:
    chosen: list[str] = []
    used = 0

    for line in lines:
        separator = 1 if chosen else 0
        if used + separator + len(line) > limit:
            break
        chosen.append(line)
        used += separator + len(line)

    if chosen:
        return "\n".join(chosen)
    if not lines:
        return ""

    return _BROKEN_ENTITY.sub("", lines[0][:limit])
