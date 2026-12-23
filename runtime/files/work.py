from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass

from ..actiontext import quoted_line
from ..host.files import Files, Kind
from . import words
from .names import is_a_name, is_in, is_same_kind, with_extension
from .places import PathRefused, Place, folder_at, is_in_a_trash, place_of, shown


class WorkRefused(Exception):
    """Why a file or a folder was left as it was, as the planner is told."""


@dataclass(frozen=True)
class Done:
    told: str
    undo: tuple[str, ...] = ()        # the lines that take it back
    has_changed: bool = True


def work(files: Files, verb: str, texts: tuple[str, ...], *, is_exact: bool = False) -> Done:
    """Do what one line asks with a file or a folder, and read on the disk that it was done.

    Args:
        files: The disk.
        verb: One that changes something.
        texts: What the line quotes.
        is_exact: Whether a new name is the one it had before, taken as it is although it ends in no known extension.

    Raises:
        WorkRefused: It cannot be done, or was not seen to be done.
    """
    try:
        return _rename(files, *texts, is_exact) if verb == words.RENAME else _WORK[verb](files, *texts)
    except PathRefused as refused:
        raise WorkRefused(str(refused)) from refused
    except OSError as refused:
        raise WorkRefused(_reason(refused, texts[0])) from refused


def _reason(refused: OSError, path: str) -> str:
    if isinstance(refused, PermissionError):
        return words.TRASH_IS_CLOSED if is_in_a_trash(path) else words.NOT_ALLOWED

    return words.FAILED.format(why=refused.strerror or refused)


def _rename(files: Files, path: str, name: str, is_exact: bool) -> Done:
    source = _source(files, path)
    if not is_a_name(name):
        raise WorkRefused(words.NOT_A_NAME)

    is_whole = is_exact or files.kind_of(source.path) is Kind.FOLDER
    new_name = name if is_whole else with_extension(name, source.name)
    if new_name == source.name:
        return Done(words.SAME_NAME, has_changed=False)

    target = Place(source.folder, new_name)
    _check_is_free(files, target, source)
    files.move(source.path, target.path)
    _check_is_done(files, source, target)
    note = words.KEPT_EXTENSION if new_name != name else ""

    return Done(_told(target) + note, (quoted_line(words.RENAME, (target.shown, source.name)),))


def _move(files: Files, path: str, destination: str) -> Done:
    source = _source(files, path)
    target = _target(files, source, destination)
    if target.name == source.name and _is_itself(files, source, target):
        return Done(words.ALREADY_THERE, has_changed=False)

    _check_is_free(files, target, source)
    files.move(source.path, target.path)
    _check_is_done(files, source, target)

    return Done(_told(target), _back(target.path, source))


def _copy(files: Files, path: str, destination: str) -> Done:
    source = _source(files, path)
    target = _target(files, source, destination)
    if _is_itself(files, source, target):
        told = words.FOLDER_ITSELF if files.kind_of(source.path) is Kind.FOLDER else words.ITSELF
        raise WorkRefused(told.format(path=source.shown))

    _check_is_free(files, target)
    try:
        files.copy(source.path, target.path)
    except OSError as refused:
        if files.kind_of(target.path) is None:
            raise

        raise WorkRefused(_reason(refused, path) + words.CUT_SHORT.format(path=target.shown)) from refused

    if files.kind_of(target.path) is None:
        raise WorkRefused(words.NOT_DONE)

    return Done(_told(target), (quoted_line(words.TRASH, (target.shown,)),))


def _make_folder(files: Files, path: str) -> Done:
    place = place_of(path)
    kind = files.kind_of(place.path)
    if kind is Kind.FOLDER:
        return Done(words.ALREADY_A_FOLDER.format(now=place.shown), has_changed=False)
    if kind is not None:
        raise WorkRefused(words.IN_THE_WAY.format(path=place.shown))

    first = place.path
    while files.kind_of(os.path.dirname(first)) is None:
        first = os.path.dirname(first)
    files.make_folder(place.path)
    if files.kind_of(place.path) is not Kind.FOLDER:
        raise WorkRefused(words.NOT_DONE)

    return Done(words.MADE.format(now=place.shown), (quoted_line(words.TRASH, (shown(first),)),))


def _trash(files: Files, path: str) -> Done:
    source = _source(files, path)
    now = files.trash(source.path)
    if files.kind_of(source.path) is not None:
        raise WorkRefused(words.NOT_DONE)

    return Done(words.NOW.format(now=shown(now)), _back(now, source)) if now else Done(words.IN_THE_TRASH)


_WORK: dict[str, Callable[..., Done]] = {
    words.MOVE: _move, words.COPY: _copy, words.MAKE_FOLDER: _make_folder, words.TRASH: _trash}


def _source(files: Files, path: str) -> Place:
    place = place_of(path)
    if files.kind_of(place.path) is None:
        raise WorkRefused(words.MISSING.format(path=place.shown))

    return Place(place.folder, _name_on_disk(files, place))


def _name_on_disk(files: Files, place: Place) -> str:
    """The name as the disk has it, which may differ from the one asked for in its capital letters."""
    try:
        names = files.names(place.folder)
    except PermissionError:      # what is in the trash may be taken out by its path and not listed
        return place.name

    if is_in(place.name, names):
        return place.name

    return next((name for name in names if name.casefold() == place.name.casefold()), place.name)


def _target(files: Files, source: Place, destination: str) -> Place:
    """Where something goes: into the folder that is named, or to a new path when that can only be one.

    A path that is not there is taken for a new one when its folder is there and it is of the same kind of file, never
    otherwise: a file moved to a folder that nobody made yet would get the name of that folder.
    """
    folder = folder_at(destination)
    kind = files.kind_of(folder)
    is_folder = files.kind_of(source.path) is Kind.FOLDER
    if kind is Kind.FOLDER:
        if is_folder and _is_within(files, folder, source.path):
            raise WorkRefused(words.INTO_ITSELF)

        return Place(folder, source.name)

    target = place_of(destination)
    if not is_folder and is_same_kind(target.name, source.name) and files.kind_of(target.folder) is Kind.FOLDER:
        return target

    raise WorkRefused((words.NO_FOLDER if kind is None else words.NOT_A_FOLDER).format(path=target.shown))


def _is_within(files: Files, folder: str, other: str) -> bool:
    """Whether a folder is another one or is in it, asked of the disk: one name may be written in several ways."""
    while not files.is_same(folder, other):
        if folder == os.path.dirname(folder):
            return False
        folder = os.path.dirname(folder)

    return True


def _check_is_free(files: Files, target: Place, source: Place | None = None) -> None:
    """Refuse to go over anything, except the file itself, whose name may only change its capital letters."""
    if files.kind_of(target.path) is None or (source is not None and _is_itself(files, source, target)):
        return

    raise WorkRefused(words.IN_THE_WAY.format(path=target.shown))


def _is_itself(files: Files, source: Place, target: Place) -> bool:
    """Whether what is in a place is the very file that goes there, whatever the capital letters of both paths."""
    return files.kind_of(target.path) is not None and files.is_same(source.path, target.path)


def _check_is_done(files: Files, source: Place, target: Place) -> None:
    if files.kind_of(target.path) is None or _is_still_there(files, source, target):
        raise WorkRefused(words.NOT_DONE)


def _is_still_there(files: Files, source: Place, target: Place) -> bool:
    """Whether something has its old name. A folder is listed only for a change of capital letters: the trash cannot be."""
    if files.kind_of(source.path) is None:
        return False

    return not files.is_same(source.path, target.path) or is_in(source.name, files.names(source.folder))


def _told(target: Place) -> str:
    return words.NOW.format(now=target.shown)


def _back(now: str, source: Place) -> tuple[str, ...]:
    """The lines that take something from where it is now to where it was."""
    folder, name = os.path.split(now)
    home = shown(source.folder)
    lines = [quoted_line(words.MOVE, (shown(now), home))] if folder != source.folder else []
    if name != source.name:
        lines.append(quoted_line(words.RENAME, (os.path.join(home, name), source.name)))

    return tuple(lines)
