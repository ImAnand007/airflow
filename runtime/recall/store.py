from __future__ import annotations

import errno
import json
import os
import tempfile

from .. import environment, support
from ..privatelog import is_owned_regular
from . import records
from .limits import MAX_FACTS, MAX_FILE_BYTES
from .records import CORRUPT_FILE_ERROR, VERSION
from .schema import Fact, fact_for

FILE_NAME = "recall.json"
FILE_MODE = 0o600
DIRECTORY_MODE = 0o700
UNSAFE_FILE_ERROR = "unsafe recall file"
UNSAFE_PATH_ERROR = "unsafe recall path"
TOO_LARGE_ERROR = "recall file is too large"
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)


def default_path() -> str:
    """Where recall lives when no path is given: FREEFALL_RECALL, else the app-support file."""
    chosen = environment.variable("RECALL")
    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


def load(path: str | None = None) -> list[Fact]:
    """The stored facts, or [] when the file is missing, raising OSError when unsafe or corrupt."""
    target = _target(path)
    try:
        entry = os.lstat(target)
    except FileNotFoundError:
        return []
    if not is_owned_regular(entry):
        raise OSError(UNSAFE_FILE_ERROR)
    try:
        text = _read_text(target)
    except FileNotFoundError:
        return []
    except UnicodeDecodeError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error
    return records.parse(text)


def save(facts: list[Fact], path: str | None = None) -> None:
    """Write the facts in one atomic owner-only file, refusing links and invalid facts."""
    target = _target(path)
    _refuse_unsafe(target)
    prepared = _normalized(facts)
    _write(target, records.encode(prepared))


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


def _read_text(path: str) -> str:
    try:
        descriptor = os.open(path, _READ_FLAGS)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise OSError(UNSAFE_FILE_ERROR) from error
        raise
    try:
        metadata = os.fstat(descriptor)
        if not is_owned_regular(metadata):
            raise OSError(UNSAFE_FILE_ERROR)
        if metadata.st_size > MAX_FILE_BYTES:
            raise OSError(TOO_LARGE_ERROR)
        with os.fdopen(descriptor, "r", encoding="utf-8") as file:
            descriptor = -1
            return file.read(MAX_FILE_BYTES + 1)
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _normalized(facts: list[Fact]) -> list[Fact]:
    prepared: list[Fact] = []
    for fact in facts:
        if not isinstance(fact, Fact):
            raise ValueError("recall only stores facts")
        clean_fact = fact_for(fact.scope, fact.key, fact.value)
        kept = [saved for saved in prepared if saved.scope != clean_fact.scope or saved.key != clean_fact.key]
        prepared = [*kept, clean_fact]
    if len(prepared) > MAX_FACTS:
        raise ValueError(f"recall holds at most {MAX_FACTS} facts")
    return prepared


def _write(path: str, payload: dict[str, object]) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=DIRECTORY_MODE, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".recall-", suffix=".json")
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
