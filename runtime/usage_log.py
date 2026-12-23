from __future__ import annotations

import os
import secrets
import time
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from . import environment, support
from .axtree import ROOT
from .callrecord import planner_fields
from .metrics import Store
from .privatelog import _ensure_directory, append_jsonl, is_owned_regular

if TYPE_CHECKING:
    from .planner import Call

USAGE_LOG = os.path.join(environment.variable("LOGS") or os.path.join(ROOT, "logs"), "usage.jsonl")

RECORDING_DATABASE_NAME = "usage.sqlite3"

TRACE_FILE_MODE = 0o600
TRACE_ID_BYTES = 8
TRACE_ID_ATTEMPTS = 8
TRACE_KINDS = frozenset({"request", "answer"})
TRACE_OPEN_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)


def usage_row(call: Call, lang: str, cloud: bool) -> dict[str, object]:
    """Build the local metadata row for one planner call."""
    return {
        "t": round(time.time(), 3),
        "lang": lang,
        "provider": call.provider,
        "model": call.model,
        "routing": call.effective_route,
        "picture": call.has_picture,
        "cloud": cloud,
        "prompt_tokens": call.prompt_tokens,
        "completion_tokens": call.completion_tokens,
        "cost_usd": call.cost_usd,
        "ms_first_token": call.ms_first_token,
        "ms_first_line": call.ms_first_line,
        "ms_total": call.ms_total,
        **planner_fields(call),
    }


def is_recording_enabled() -> bool:
    """Report whether usage recording is on, reading the flag the metrics store honours."""
    folder = os.path.expanduser(os.path.join(support.APPLICATION_SUPPORT, support.FOLDER_NAME))

    return Store(Path(folder) / RECORDING_DATABASE_NAME).enabled()


def write_usage(path: str, row: dict[str, object]) -> None:
    """Append one metadata row to the local usage log, unless recording is off."""
    from . import preferences
    if not preferences.metrics() or not is_recording_enabled():
        return

    append_jsonl(path, row)


def clear(folder: str | None = None) -> int:
    """Remove the owner's usage log and its rotations, returning how many files were removed."""
    location = folder if folder is not None else os.path.dirname(USAGE_LOG)
    base = os.path.basename(USAGE_LOG)
    removed = 0
    for name in _log_names(location, base):
        removed += _remove_owned_regular(os.path.join(location, name))

    return removed


def _log_names(folder: str, base: str) -> list[str]:
    try:
        names = os.listdir(folder)
    except OSError:
        return []

    return sorted(name for name in names if name == base or _is_rotation(name, base))


def _is_rotation(name: str, base: str) -> bool:
    prefix = base + "."
    if not name.startswith(prefix):
        return False

    suffix = name[len(prefix):]
    return bool(suffix) and suffix.isascii() and suffix.isdigit()


def _remove_owned_regular(path: str) -> int:
    try:
        entry = os.lstat(path)
    except OSError:
        return 0
    if not is_owned_regular(entry):
        return 0

    try:
        os.remove(path)
    except OSError:
        return 0

    return 1


def _is_supported_trace_name(name: str) -> bool:
    if not name or name != os.path.basename(name):
        return False

    if "/" in name or "\\" in name or "\x00" in name:
        return False

    return any(name.endswith(f"-{kind}.txt") for kind in TRACE_KINDS)


def _canonical_folder(folder: str) -> str:
    return os.path.normpath(folder) if folder else ""


def _open_trace_file(folder: str, name: str) -> tuple[int, tuple[int, int]]:
    folder = _canonical_folder(folder)
    _ensure_directory(folder)
    descriptor = os.open(os.path.join(folder, name), TRACE_OPEN_FLAGS, TRACE_FILE_MODE)
    try:
        entry = os.fstat(descriptor)
        if not is_owned_regular(entry):
            raise OSError("unsafe trace file")
    except OSError:
        os.close(descriptor)
        raise

    return descriptor, (entry.st_dev, entry.st_ino)


def _write_trace_file(descriptor: int, text: str) -> None:
    try:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            fchmod(descriptor, TRACE_FILE_MODE)
        trace_file = os.fdopen(descriptor, "w", encoding="utf-8")
    except OSError:
        os.close(descriptor)
        raise

    with trace_file:
        trace_file.write(text)


def _remove_partial_trace(folder: str, name: str, identity: tuple[int, int]) -> None:
    path = os.path.join(folder, name)
    try:
        entry = os.lstat(path)
        if is_owned_regular(entry) and (entry.st_dev, entry.st_ino) == identity:
            os.remove(path)
    except OSError:
        return


def _create_trace_file(folder: str, name: str, text: str) -> bool:
    """Create one new trace file without overwriting or following symlinks."""
    if not _is_supported_trace_name(name):
        return False

    canonical_folder = _canonical_folder(folder)
    try:
        descriptor, identity = _open_trace_file(canonical_folder, name)
    except OSError:
        return False

    try:
        _write_trace_file(descriptor, text)
    except (OSError, UnicodeError):
        _remove_partial_trace(canonical_folder, name, identity)
        return False

    return True


def write_trace(folder: str, kind: str, text: str) -> str | None:
    """Write one trace file with a fresh opaque id and return that id, or None on failure."""
    if kind not in TRACE_KINDS:
        return None

    for _ in range(TRACE_ID_ATTEMPTS):
        trace_id = secrets.token_hex(TRACE_ID_BYTES)
        if _create_trace_file(folder, f"{trace_id}-{kind}.txt", text):
            return trace_id

    return None


def _request_text(messages: list[dict[str, object]]) -> str:
    content = messages[-1]["content"]
    if isinstance(content, str):
        return content

    return "\n".join(part["text"] if part["type"] == "text" else "[a picture is attached]" for part in content)


class Trace:
    def __init__(self, folder: str | None) -> None:
        self._folder = folder
        self._trace_id: str | None = None

    @classmethod
    def start(cls, messages: list[dict[str, object]], environ: Mapping[str, str] | None = None) -> Trace:
        """Open a trace when the environment names a folder and write the request message."""
        trace = cls(environment.variable("TRACE", environ))
        trace.request(messages)

        return trace

    def request(self, messages: list[dict[str, object]]) -> None:
        """Write the last message of a request when tracing is enabled."""
        if not self._folder:
            return

        self._trace_id = write_trace(self._folder, "request", _request_text(messages))

    def answer(self, text: str) -> None:
        """Write the answer of a request when tracing is enabled."""
        if not self._folder or self._trace_id is None:
            return

        _create_trace_file(self._folder, f"{self._trace_id}-answer.txt", text)
