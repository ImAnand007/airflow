from __future__ import annotations

from .. import lang


def task_message(language: str, name: str) -> str:
    """Read a task message in the conversation language, falling back to English."""
    try:
        block = lang.document(language).get("realtime", {})
    except (KeyError, ValueError):
        block = {}

    messages = block.get("task_messages", {}) if isinstance(block, dict) else {}
    message = messages.get(name) if isinstance(messages, dict) else None
    if isinstance(message, str) and message:
        return message

    return lang.document("en")["realtime"]["task_messages"][name]
