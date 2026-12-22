from __future__ import annotations

import re

# "Delete message — delete-msg_000023d": a page tells its repeated names apart with the id of each control.
_IDENTIFIER = re.compile(r"\s+[—–-]\s+(?=\S*[\d_])[a-z]+(?:[-_][A-Za-z0-9]+)+$")
_ADDITION = re.compile(r"\s+—\s.*$", re.DOTALL)


def without_identifier(label: str) -> str:
    """The name of a control without the internal id its page writes after a dash."""
    return _IDENTIFIER.sub("", label)


def shared_name(label: str) -> str:
    """The part of a name that other controls can have too: what comes before a dash its page adds."""
    return _ADDITION.sub("", without_identifier(label)).strip()
