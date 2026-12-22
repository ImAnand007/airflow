from __future__ import annotations

import json
import shutil
import threading
import time
from typing import Callable

from ..planner import BrainError, Call, system_prompt
from ..usage import ClaudeUsage, failure_status, fields
from .catalogue import ProgramSettings
from .process import Process, Runner, subprocess_runner
from .program import ProgramBrain, ProgramProvider, json_event
from .warm import WarmPool

STRICT_FLAGS = ("--tools", "", "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config",
                "--output-format", "stream-json", "--include-partial-messages", "--verbose")


def _is_haiku(model: str) -> bool:
    return "haiku" in model.lower()


class ClaudeParser:
    def __init__(self, call: Call) -> None:
        self._usage = ClaudeUsage(call)
        self.finished = False

    def feed(self, line: str) -> str:
        """Read one line of `--output-format stream-json`; return the text delta it carries."""
        event = json_event(line)
        if event is None:
            return ""
        kind = event.get("type")
        if kind == "result":
            self._usage.update(event.get("usage"))
        if kind == "error" or event.get("is_error") or kind == "assistant" and event.get("error"):
            raise BrainError("claude failed", failure_status(event.get("error")) or failure_status(event))
        if kind != "stream_event":
            return ""

        inner = fields(event.get("event"))
        match inner.get("type"):
            case "error":
                raise BrainError("claude failed", failure_status(inner.get("error")))
            case "message_start":
                self._usage.update(fields(inner.get("message")).get("usage"))
            case "message_delta":
                self._usage.update(inner.get("usage"))
            case "message_stop":
                self.finished = True
            case "content_block_delta":
                return _delta_text(fields(inner.get("delta")))

        return ""


def _delta_text(delta: dict[str, object]) -> str:
    text = delta.get("text")

    return text if delta.get("type") == "text_delta" and isinstance(text, str) else ""


def message_event(request: str) -> str:
    """One `--input-format stream-json` user message, the way a waiting claude expects it."""
    event = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": request}]}}

    return json.dumps(event) + "\n"


class ClaudeProvider(ProgramProvider):
    name = "claude"

    def __init__(self, settings: ProgramSettings, which: Callable[..., str | None] = shutil.which,
                 runner: Runner = subprocess_runner, clock: Callable[[], float] = time.monotonic,
                 cwd: str | None = None, sees_content: bool | None = None,
                 timer: Callable[..., object] = threading.Timer):
        super().__init__(settings, which, runner, cwd, sees_content)
        self._clock = clock
        self._timer = timer
        self._pool = WarmPool(self._start_waiting, clock=clock, timer=timer)

    def _with_settings(self, settings: ProgramSettings) -> ClaudeProvider:
        return ClaudeProvider(settings, which=self._which, runner=self._runner, clock=self._clock,
                              cwd=self._cwd, sees_content=self._sees_content, timer=self._timer)

    def warm(self) -> None:
        """Start one claude waiting for a request, so its start-up is not on the request's clock."""
        if self.usable():
            self._pool.warm()

    def brain(self) -> ProgramBrain:
        """The streaming brain over the claude program, using the selected model and effort."""
        self._binary_path()

        return ProgramBrain(name=self.name, model=self._settings.model, arguments=self._arguments,
                            parser=ClaudeParser, runner=self._runner, cwd=self._working_directory(),
                            timeout_in_seconds=self._settings.timeout_in_seconds,
                            sees_content=self._content(), pool=self._pool, message=message_event,
                            thinking_arguments=self._thinking_arguments if self._can_think_more() else None)

    def _can_think_more(self) -> bool:
        return bool(self._settings.thinking_effort) and not _is_haiku(self._settings.model)

    def _arguments(self, system: str, request: str) -> list[str]:
        return [self._binary_path(), "-p", request, *self._flags(self._settings.effort), "--system-prompt", system]

    def _thinking_arguments(self, system: str, request: str) -> list[str]:
        effort = self._settings.thinking_effort
        return [self._binary_path(), "-p", request, *self._flags(effort), "--system-prompt", system]

    def _waiting_arguments(self, system: str) -> list[str]:
        return [self._binary_path(), "-p", "--input-format", "stream-json", *self._flags(self._settings.effort),
                "--system-prompt", system]

    def _flags(self, effort: str) -> list[str]:
        flags = ["--model", self._settings.model]
        if effort and not _is_haiku(self._settings.model):
            flags += ["--effort", effort]

        return flags + list(STRICT_FLAGS)

    def _start_waiting(self) -> Process:
        return self._runner(self._waiting_arguments(system_prompt()), self._working_directory(),
                            self._settings.timeout_in_seconds)
