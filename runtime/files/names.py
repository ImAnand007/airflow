from __future__ import annotations

import os
import re
import unicodedata

AN_EXTENSION = re.compile(r"\.(?=[a-z0-9]{0,8}[a-z])[a-z0-9]{1,8}", re.IGNORECASE)


def is_a_name(text: str) -> bool:
    """Whether a text can be the name of a file: no folder in it, and not hidden."""
    return bool(text) and os.sep not in text and "\0" not in text and not text.startswith(".")


def with_extension(name: str, before: str) -> str:
    """A new name for a file, with the extension it had when the new one has none ("trip" for "a.jpg" is "trip.jpg")."""
    had = os.path.splitext(before)[1]

    return name if AN_EXTENSION.fullmatch(os.path.splitext(name)[1]) else name + had


def is_same_kind(name: str, other: str) -> bool:
    """Whether two names have the same extension, and one at all."""
    extension = os.path.splitext(name)[1].lower()

    return bool(extension) and extension == os.path.splitext(other)[1].lower()


def is_in(name: str, names: list[str]) -> bool:
    """Whether a folder has exactly this name: a disk may write its accents another way."""
    return unicodedata.normalize("NFC", name) in {unicodedata.normalize("NFC", each) for each in names}
