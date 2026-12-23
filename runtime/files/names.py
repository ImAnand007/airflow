from __future__ import annotations

import os
import unicodedata

from ..site_catalog import config

ENDINGS = "file_endings"


def is_a_name(text: str) -> bool:
    """Whether a text can be the name of a file: no folder in it, and not hidden."""
    return bool(text) and os.sep not in text and "\0" not in text and not text.startswith(".")


def with_extension(name: str, before: str) -> str:
    """A new name for a file, with the extension it had when the new one has none ("trip" for "a.jpg" is "trip.jpg").

    An ending that no file is known to have is part of the name: "Acme S.A" for "a.pdf" is "Acme S.A.pdf".
    """
    had = os.path.splitext(before)[1]

    if not had or is_same_kind(name, before) or _is_an_extension(os.path.splitext(name)[1]):
        return name

    return name.removesuffix(".") + had


def _is_an_extension(ending: str) -> bool:
    return ending[1:].lower() in (config().get(ENDINGS) or ())


def is_same_kind(name: str, other: str) -> bool:
    """Whether two names have the same extension, and one at all."""
    extension = os.path.splitext(name)[1].lower()

    return bool(extension) and extension == os.path.splitext(other)[1].lower()


def is_in(name: str, names: list[str]) -> bool:
    """Whether a folder has exactly this name: a disk may write its accents another way."""
    return unicodedata.normalize("NFC", name) in {unicodedata.normalize("NFC", each) for each in names}
