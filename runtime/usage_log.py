from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING

from . import environment
from .axtree import ROOT

if TYPE_CHECKING:
    from .planner import Call

USAGE_LOG = os.path.join(environment.variable("LOGS") or os.path.join(ROOT, "logs"), "usage.jsonl")

_trace_count = 0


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


def write_trace(folder: str, kind: str, text: str) -> None:
    """Write one developer trace file, ignoring filesystem failures."""
    global _trace_count

    try:
        os.makedirs(folder, exist_ok=True)
        if kind == "request":
            _trace_count += 1

        path = os.path.join(folder, f"{_trace_count:03d}-{kind}.txt")
        with open(path, "w", encoding="utf-8") as trace_file:
            trace_file.write(text)
    except OSError:
        return


class Trace:
    def __init__(self, folder: str | None) -> None:
        self._folder = folder

    @classmethod
    def start(cls, messages: list[dict[str, object]]) -> Trace:
        """Open a trace when the environment names a folder and write the request message."""
        trace = cls(environment.variable("TRACE"))
        trace.request(messages)

        return trace

    def request(self, messages: list[dict[str, object]]) -> None:
        """Write the last message of a request when tracing is enabled."""
        if not self._folder:
            return

        content = messages[-1]["content"]
        text = content if isinstance(content, str) else content[0]["text"] + "\n[a picture is attached]"
        write_trace(self._folder, "request", text)

    def answer(self, text: str) -> None:
        """Write the answer of a request when tracing is enabled."""
        if self._folder:
            write_trace(self._folder, "answer", text)
