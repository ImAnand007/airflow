from __future__ import annotations

from . import lang

FALLBACK_LANGUAGE = "en"


def message(language: str, name: str) -> str:
    """One save failure wording in `language`, falling back to English."""
    for code in (language, FALLBACK_LANGUAGE):
        try:
            block = lang.load(code).fast.get("save")
        except KeyError:
            continue
        text = block.get(name) if isinstance(block, dict) else None
        if isinstance(text, str) and text:
            return text

    return name


def panel_failure(language: str, name: str, closed: bool) -> str:
    """A save failure after a panel appeared, saying whether that panel was closed."""
    state = message(language, "closed" if closed else "open")

    return f"{message(language, name)} ({state})"
