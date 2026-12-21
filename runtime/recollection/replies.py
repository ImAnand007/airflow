from __future__ import annotations

from .enums import CommandKind
from .pack import Replies, load_pack
from .schema import Command


def _template(replies: Replies, name: str) -> str:
    match name:
        case "remembered":
            return replies.remembered
        case "updated":
            return replies.updated
        case "value":
            return replies.value
        case "missing":
            return replies.missing
        case "forgotten":
            return replies.forgotten
        case "cleared":
            return replies.cleared
        case "invalid":
            return replies.invalid
        case "refused":
            return replies.refused
        case "unavailable":
            return replies.unavailable
        case _:
            return ""


def message(language: str, name: str, *, key: str = "", value: str = "") -> str:
    """One localized recollection sentence, with the key and value filled in.

    Args:
        language: The language whose sentence is read.
        name: The reply name, such as "remembered" or "missing".
        key: The folded key the command names.
        value: The folded value the command carries.

    Returns:
        The sentence, or "" when the language has no such reply.
    """
    try:
        pack = load_pack(language)
    except ValueError:
        return ""
    if pack is None:
        return ""

    template = _template(pack.replies, name)
    if not template:
        return ""

    return template.format(key=key, value=value)


def _reply_name(command: Command, known_value: str | None) -> str:
    match command.kind:
        case CommandKind.REMEMBER:
            return "remembered"
        case CommandKind.EDIT:
            return "updated"
        case CommandKind.ASK:
            return "missing" if known_value is None else "value"
        case CommandKind.FORGET:
            return "forgotten"
        case CommandKind.CLEAR:
            return "cleared"


def reply(command: Command, language: str, known_value: str | None = None) -> str:
    """The localized answer for a recollection command.

    Args:
        command: The command to answer.
        language: The language whose sentence is read.
        known_value: A stored value for an ask, or None when the key is unknown.

    Returns:
        The sentence to speak or show.
    """
    name = _reply_name(command, known_value)
    if command.kind is CommandKind.ASK:
        value = known_value or ""
    else:
        value = command.value

    return message(language, name, key=command.key, value=value)
