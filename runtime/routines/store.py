from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date

from .. import environment, support
from ..privatelog import is_owned_regular
from .schema import MAX_STEPS, PLANNER, Routine, RoutineStep, fold_name

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None

FILE_NAME = "routines.json"
VERSION = 1
FILE_MODE = 0o600
DIRECTORY_MODE = 0o700
MAX_ROUTINES = 50
UNSAFE_FILE_ERROR = "unsafe routines file"
UNSAFE_PATH_ERROR = "unsafe routines path"
LOCK_SUFFIX = ".lock"
LOCK_TIMEOUT_SECONDS = 1.0
LOCK_POLL_SECONDS = 0.02
LOCK_BUSY_ERROR = "another process is writing the routines file"
LOCK_UNAVAILABLE_ERROR = "no file locking is available on this platform"
_LOCK_FLAGS = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def default_path() -> str:
    """Where the routines live: FREEFALL_ROUTINES, else the Freefall app-support file."""
    chosen = environment.variable("ROUTINES")
    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


class RoutineStore:
    """The named routines of one Mac, in one owner-only atomic file."""

    def __init__(self, path: str | None = None) -> None:
        self.path = _target(path)
        self._routines = self._read()

    def items(self) -> list[Routine]:
        """Every saved routine, in the order it was last saved."""
        return list(self._routines)

    def get(self, name: str) -> Routine | None:
        """The routine saved under this name, or None."""
        wanted = fold_name(name)
        return next((routine for routine in self._routines if routine.name == wanted), None)

    def put(self, routine: Routine) -> None:
        """Keep a routine under its name, replacing one already saved, and persist."""
        today = date.today().isoformat()
        stamped = replace(routine, made=routine.made or today, last=today)
        with _exclusive(self.path):
            kept = [saved for saved in self._read() if saved.name != stamped.name]
            self._routines = [*kept, stamped][-MAX_ROUTINES:]
            self._write()

    def remove(self, name: str) -> bool:
        """Drop the routine saved under this name, saying whether there was one."""
        wanted = fold_name(name)
        with _exclusive(self.path):
            saved = self._read()
            kept = [routine for routine in saved if routine.name != wanted]
            if len(kept) == len(saved):
                return False
            self._routines = kept
            self._write()
            return True

    def _read(self) -> list[Routine]:
        try:
            entry = os.lstat(self.path)
        except FileNotFoundError:
            return []
        if not is_owned_regular(entry):
            raise OSError(UNSAFE_FILE_ERROR)
        try:
            with open(self.path, encoding="utf-8") as file:
                document = json.load(file)
        except (OSError, ValueError):
            return []
        return _parse(document)

    def _write(self) -> None:
        _refuse_unsafe(self.path)
        payload = {"version": VERSION, "routines": [_as_dict(routine) for routine in self._routines]}
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, mode=DIRECTORY_MODE, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".routines-", suffix=".json")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2, sort_keys=True)
                file.write("\n")
            os.chmod(temporary, FILE_MODE)
            os.replace(temporary, self.path)
        except BaseException:
            _discard(temporary)
            raise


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


def _lock_path(path: str) -> str:
    return path + LOCK_SUFFIX


@contextmanager
def _exclusive(path: str) -> Iterator[None]:
    """Hold the store's lock for one read-modify-write, or raise OSError."""
    descriptor = _acquire_lock(path)
    try:
        yield
    finally:
        _release_lock(descriptor)
        os.close(descriptor)


def _acquire_lock(path: str) -> int:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=DIRECTORY_MODE, exist_ok=True)
    descriptor = os.open(_lock_path(path), _LOCK_FLAGS, FILE_MODE)
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    while not _try_lock(descriptor):
        if time.monotonic() >= deadline:
            os.close(descriptor)
            raise OSError(LOCK_BUSY_ERROR)
        time.sleep(LOCK_POLL_SECONDS)
    return descriptor


def _try_lock(descriptor: int) -> bool:
    if fcntl is not None:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True
    if msvcrt is not None:
        try:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    raise OSError(LOCK_UNAVAILABLE_ERROR)


def _release_lock(descriptor: int) -> None:
    if fcntl is not None:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)


def _parse(document: object) -> list[Routine]:
    if not isinstance(document, dict) or document.get("version") != VERSION:
        return []
    raw = document.get("routines")
    if not isinstance(raw, list):
        return []
    return [routine for routine in (_from_dict(entry) for entry in raw) if routine is not None][-MAX_ROUTINES:]


def _from_dict(entry: object) -> Routine | None:
    if not isinstance(entry, dict):
        return None
    name = entry.get("name")
    steps = entry.get("steps")
    if not isinstance(name, str) or not name.strip() or not isinstance(steps, list):
        return None
    parsed = [_step_from_dict(item) or RoutineStep(PLANNER) for item in steps[:MAX_STEPS]]
    return Routine(name=fold_name(name), app=_text(entry.get("app")), place=_text(entry.get("place")),
                   lang=_text(entry.get("lang")), steps=tuple(parsed), made=_text(entry.get("made")),
                   last=_text(entry.get("last")))


def _step_from_dict(entry: object) -> RoutineStep | None:
    if not isinstance(entry, dict):
        return None
    verb = entry.get("verb")
    if not isinstance(verb, str) or not verb:
        return None
    ordinal = entry.get("ordinal")
    return RoutineStep(verb=verb, role=_text(entry.get("role")), label=_text(entry.get("label")),
                       text=_text(entry.get("text")),
                       ordinal=ordinal if isinstance(ordinal, int) and not isinstance(ordinal, bool) else 0,
                       target_role=_text(entry.get("target_role")),
                       target_label=_text(entry.get("target_label")),
                       opens_in_new_tab=bool(entry.get("opens_in_new_tab")))


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _as_dict(routine: Routine) -> dict:
    steps = [{"verb": step.verb, "role": step.role, "label": step.label, "text": step.text,
              "ordinal": step.ordinal, "target_role": step.target_role,
              "target_label": step.target_label, "opens_in_new_tab": step.opens_in_new_tab}
             for step in routine.steps]
    return {"name": routine.name, "app": routine.app, "place": routine.place, "lang": routine.lang,
            "made": routine.made, "last": routine.last, "steps": steps}


def _discard(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        return
