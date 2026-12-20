from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from ..actions import Action, ParseError, parse_line
from . import settings
from .resolver import Found

REFERENCE = re.compile(r'@(?:"(?P<description>[^"]*)"|(?P<token>[A-Za-z][A-Za-z0-9_]*))')

Resolve = Callable[[str], Found | None]


class ReferenceError(ValueError):
    pass


def within_limit(raw_lines: Sequence[str]) -> list[str]:
    """The lines one tool call may carry, at most the named number per call."""
    return list(raw_lines)[:settings.maximum_lines_per_call()]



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
            raise ReferenceError(f"could not resolve {match.group(0)}")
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
