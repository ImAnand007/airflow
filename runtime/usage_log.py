from __future__ import annotations

import json
import os
import secrets
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING

from . import environment
from .axtree import ROOT

if TYPE_CHECKING:
    from .planner import Call

USAGE_LOG = os.path.join(environment.variable("LOGS") or os.path.join(ROOT, "logs"), "usage.jsonl")

TRACE_FILE_MODE = 0o600
TRACE_ID_BYTES = 8
TRACE_ID_ATTEMPTS = 8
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
        "cached_tokens": call.cached_tokens,
        "completion_tokens": call.completion_tokens,
        "cost_usd": call.cost_usd,
        "ms_first_token": call.ms_first_token,
        "ms_first_line": call.ms_first_line,
        "ms_total": call.ms_total,
    }


def write_usage(path: str, row: dict[str, object]) -> None:
    """Append one metadata row to the local usage log, ignoring filesystem failures."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as usage_file:
            usage_file.write(json.dumps(row) + "\n")
    except OSError:
        return


def _create_trace_file(folder: str, name: str, text: str) -> bool:
    """Create one new trace file without overwriting or following symlinks."""
    try:
        os.makedirs(folder, exist_ok=True)
        descriptor = os.open(os.path.join(folder, name), TRACE_OPEN_FLAGS, TRACE_FILE_MODE)
    except OSError:
        return False

    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as trace_file:
            trace_file.write(text)
    except OSError:
        return False

    return True


def write_trace(folder: str, kind: str, text: str) -> str | None:
    """Write one trace file with a fresh opaque id and return that id, or None on failure."""
    for _ in range(TRACE_ID_ATTEMPTS):
        trace_id = secrets.token_hex(TRACE_ID_BYTES)
        if _create_trace_file(folder, f"{trace_id}-{kind}.txt", text):
            return trace_id

    return None


def _request_text(messages: list[dict[str, object]]) -> str:
    content = messages[-1]["content"]
    if isinstance(content, str):
        return content

    return content[0]["text"] + "\n[a picture is attached]"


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
