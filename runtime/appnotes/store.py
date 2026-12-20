from __future__ import annotations

import json
import os
import tempfile

from .. import environment, support
from ..privatelog import is_owned_regular
from . import collect
from .schema import AppNote

FILE_NAME = "app-notes.json"
VERSION = 1
FILE_MODE = 0o600
DIRECTORY_MODE = 0o700
UNSAFE_FILE_ERROR = "unsafe app-notes file"
UNSAFE_PATH_ERROR = "unsafe app-notes path"


def default_path() -> str:
    """Where the notes live when no path is given: FREEFALL_APP_NOTES, else the app-support file."""
    chosen = environment.variable("APP_NOTES")
    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


def load(path: str | None = None) -> list[AppNote]:
    """The stored notes, or [] when the file is missing, unreadable or another version.

    A link or a file this user does not own is refused, never followed.
    """
    target = _target(path)
    try:
        entry = os.lstat(target)
    except FileNotFoundError:
        return []
    if not is_owned_regular(entry):
        raise OSError(UNSAFE_FILE_ERROR)
    return collect.bounded(_parse(target))


def save(notes: list[AppNote], path: str | None = None) -> None:
    """Write the notes in one atomic, owner-only file, refusing to write through a link."""
    target = _target(path)
    _refuse_unsafe(target)
    payload = {"version": VERSION, "notes": [_as_dict(note) for note in collect.bounded(notes)]}
    _write(target, payload)


def _target(path: str | None) -> str:
    target = os.path.expanduser(path) if path else default_path()
    name = os.path.basename(target)
    if not name or name in (".", ".."):
        raise OSError(UNSAFE_PATH_ERROR)
    return target


def _refuse_unsafe(path: str) -> None:
    try:
        entry = os.lstat(path)
    except FileNotFoundError:
        return
    if not is_owned_regular(entry):
        raise OSError(UNSAFE_FILE_ERROR)


def _parse(path: str) -> list[AppNote]:
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except (OSError, ValueError):
        return []
    if not isinstance(document, dict) or document.get("version") != VERSION:
        return []
    raw = document.get("notes")
    if not isinstance(raw, list):
        return []
    return [_as_note(entry) for entry in raw if _is_note(entry)]


def _is_note(entry: object) -> bool:
    return (isinstance(entry, dict) and isinstance(entry.get("app_name"), str)
            and isinstance(entry.get("text"), str))


def _as_note(entry: dict) -> AppNote:
    bundle_id = entry.get("bundle_id")
    return AppNote(bundle_id=bundle_id if isinstance(bundle_id, str) else "",
                   app_name=entry["app_name"], text=entry["text"])


def _as_dict(note: AppNote) -> dict:
    return {"bundle_id": note.bundle_id, "app_name": note.app_name, "text": note.text}


def _write(path: str, payload: dict) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=DIRECTORY_MODE, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".app-notes-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2, sort_keys=True)
            file.write("\n")
        os.chmod(temporary, FILE_MODE)
        os.replace(temporary, path)
    except BaseException:
        _discard(temporary)
        raise


def _discard(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        return
