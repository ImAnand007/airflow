from __future__ import annotations

from dataclasses import fields

from .enums import CommandKind
from .pack import Replies, load_pack
from .schema import Command

_REPLY_FIELDS = frozenset(field.name for field in fields(Replies))
_COMMAND_REPLIES = {
    CommandKind.REMEMBER: "remembered",
    CommandKind.EDIT: "updated",
    CommandKind.FORGET: "forgotten",
    CommandKind.CLEAR: "cleared",
}


def _template(replies: Replies, name: str) -> str:
    if name not in _REPLY_FIELDS:
        return ""

    return getattr(replies, name, "")


def message(language: str, name: str, *, key: str = "", value: str = "") -> str:
    """One localized recollection sentence, with the key and value filled in.

    Args:
        language: The language whose sentence is read.
        name: The reply name, such as "remembered" or "missing".
        key: The folded key the command names.
        value: The folded value the command carries.

    Returns:
        The sentence, or "" when the language or reply name has no sentence.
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
    if command.kind is CommandKind.ASK:
        return "missing" if known_value is None else "value"

    return _COMMAND_REPLIES.get(command.kind, "")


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
    value = (known_value or "") if command.kind is CommandKind.ASK else command.value

    return message(language, name, key=command.key, value=value)
