from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from ..actions import Action, ParseError, parse_line
from ..fast import config
from . import settings
from .arguments import lines_of
from .resolver import Found

REFERENCE = re.compile(r'@(?:"(?P<description>[^"]*)"|(?P<token>[A-Za-z][A-Za-z0-9_]*))')
ANNOTATION_VERBS = frozenset({"draw", "note", "erase"})

Resolve = Callable[[str], Found | None]


class ReferenceError(ValueError):
    pass


def line_limit() -> int:
    """The lines one tool call may carry: the stricter of the realtime and shared limits."""
    return min(settings.maximum_lines_per_call(), int(config()["chain_lines"]))


def within_limit(raw_lines: Sequence[str]) -> list[str]:
    """The lines one tool call may carry, at most the stricter limit."""
    return list(raw_lines)[:line_limit()]


def requested_lines(arguments: Mapping[str, object]) -> list[str] | None:
    """The action lines of a tool call, or None when the argument is malformed."""
    value = arguments.get("lines")
    if isinstance(value, str):
        return lines_of(value)
    if not isinstance(value, (list, tuple)) or not all(isinstance(line, str) for line in value):
        return None
    return lines_of(value)


def is_annotation(action: Action) -> bool:
    """Whether an action only draws on the overlay."""
    return action.verb in ANNOTATION_VERBS


def parse(raw: str, resolve: Resolve, reference: Resolve) -> Action | None:
    """One tool line, its references resolved, as an action; None for a blank line.

    Raises:
        ReferenceError: when a description or a reference cannot be resolved.
        ParseError: when the rewritten line is not a known action line.
    """
    return parse_line(rewrite(raw, resolve, reference))


def rewrite(raw: str, resolve: Resolve, reference: Resolve) -> str:
    """A tool line with every @ reference replaced by the target the executor reads."""
    out: list[str] = []
    last = 0
    for match in REFERENCE.finditer(raw):
        found = _lookup(match, resolve, reference)
        if found is None:
            raise ReferenceError(settings.result("unresolved_reference", reference=match.group(0)))
        out.append(raw[last:match.start()])
        out.append(found.target())
        last = match.end()
    out.append(raw[last:])

    return "".join(out)


def _lookup(match: re.Match[str], resolve: Resolve, reference: Resolve) -> Found | None:
    description = match["description"]
    if description is not None:
        return resolve(description)
    return reference(match["token"])
