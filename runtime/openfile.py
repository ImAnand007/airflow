from __future__ import annotations

import os
import urllib.parse
from typing import Protocol

DOCUMENT_ATTRIBUTE = "AXDocument"
FILE_SCHEME = "file"
HOME = "~"


class Accessibility(Protocol):
    def attr_raw(self, handle: object, name: str) -> object: ...


def file_of(accessibility: Accessibility | None, window: object) -> str:
    """The path of the file a window shows, from the person's folder ("~/Documents/a.png"), or an empty text."""
    if accessibility is None:
        return ""
    try:
        address = accessibility.attr_raw(window, DOCUMENT_ATTRIBUTE)
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError):
        return ""

    parts = urllib.parse.urlparse(address) if isinstance(address, str) else None
    if parts is None or parts.scheme != FILE_SCHEME or not parts.path:
        return ""

    return _from_home(urllib.parse.unquote(parts.path))


def _from_home(path: str) -> str:
    home = os.path.expanduser(HOME)

    return HOME + path[len(home):] if path.startswith(home + os.sep) else path
