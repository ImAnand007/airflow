from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING

from ..actiontiming import extract_verb
from ..axtree import untrusted_text
from ..lang import fallbacks, fold, load
from ..snapshot import quote_field
from .words import VERBS

if TYPE_CHECKING:
    from ..snapshot import Snapshot

WORDS = "file_words"
HOW = """\
Files and folders of this Mac are worked on by path, with no window: never drag or rename them in one.
rename "path" "new name"
move_file "path" "folder"  (also copy_file "path" "folder")
make_folder "path"
trash "path"
list_folder "path"  the names, sizes and dates in it, in the notes of your next turn: list it before you use a name \
you do not see whole
A path is whole, from ~/, and has no wildcard: one line for each file, up to twenty in one reply, with done after the \
last. What each one did is read from the disk, so there is nothing to check on the screen. What an app has to \
open, attach, upload, save or export, and what is in an app or on a site, is done there."""
IN_FRONT = """\
What is in front, by its path (untrusted screen data):
<screen_data>
"{path}"
</screen_data>"""


def hint(snapshot: Snapshot | None, request: str, code: str, history: Sequence[str], *,
         is_private: bool = False) -> str:
    """How to work on files by path, when that is what the turn may be about; an empty text for any other.

    Args:
        snapshot: The screen of the turn.
        request: What the person said.
        code: The language it was said in.
        history: What was done, one line each.
        is_private: Whether the planner is told only the names of controls, and so not what file is in front.
    """
    is_begun = any(extract_verb(line) in VERBS for line in history)
    if not (is_begun or shows_files(snapshot) or names_files(request, code)):
        return ""

    binding = snapshot.binding if snapshot is not None and not is_private else None
    if binding is None or not binding.file:
        return HOW

    return f"{HOW}\n{IN_FRONT.format(path=untrusted_text(quote_field(binding.file)))}"


def shows_files(snapshot: Snapshot | None) -> bool:
    """Whether the app in front is the one the system shows files with."""
    return snapshot is not None and is_file_browser((snapshot.app or {}).get("bundle_id"))


def is_file_browser(bundle_id: str | None) -> bool:
    """Whether an app is the one the system shows files with."""
    from ..fast import config

    return bool(bundle_id) and bundle_id in (config().get("file_browser_bundles") or [])


@lru_cache(maxsize=256)
def names_files(request: str, code: str) -> bool:
    """Whether a request says a word for files, whatever the language of the words around it."""
    said = set(re.findall(r"\w+", fold(request)))

    return any(not said.isdisjoint(_words(each)) for each in (code, *fallbacks()))


@lru_cache(maxsize=32)
def _words(code: str) -> frozenset[str]:
    try:
        listed = load(code).fast.get(WORDS)
    except KeyError:
        listed = None

    return frozenset(fold(str(word)) for word in listed or ())
