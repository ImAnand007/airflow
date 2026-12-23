from __future__ import annotations

import os
import urllib.parse
from collections.abc import Iterator, Mapping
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

    return _from_home(_path_of(address))


def folder_shown(window: Mapping[str, object]) -> str:
    """The folder that a window shows, from the files it has in it: the one its title names, or an empty text."""
    title = str(window.get("title") or "")
    folders = {os.path.dirname(path) for address in _addresses(window) if (path := _path_of(address).rstrip(os.sep))}
    named = [folder for folder in folders if title and os.path.basename(folder) == title]

    return _from_home(named[0]) if len(named) == 1 else ""


def _addresses(node: Mapping[str, object]) -> Iterator[object]:
    waiting = [node]
    while waiting:
        each = waiting.pop()
        yield each.get("url")
        waiting.extend(each.get("children") or ())


def _path_of(address: object) -> str:
    parts = urllib.parse.urlparse(address) if isinstance(address, str) else None

    return urllib.parse.unquote(parts.path) if parts is not None and parts.scheme == FILE_SCHEME else ""


def _from_home(path: str) -> str:
    home = os.path.expanduser(HOME)

    return HOME + path[len(home):] if path.startswith(home + os.sep) else path
