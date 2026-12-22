from __future__ import annotations

import json
import shutil
from typing import Callable

from ..planner import BrainError, Call
from ..usage import failure_status, fields, read_codex_usage
from .catalogue import ProgramSettings
from .process import Runner, subprocess_runner
from .program import ProgramBrain, ProgramProvider, json_event

STRICT_FLAGS = ("--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                "--ignore-rules", "--ignore-user-config", "--color", "never", "--json")
MAX_TRACKED_MESSAGES = 128
INCONSISTENT_MESSAGE_ERROR = "codex sent an inconsistent message"
EXCESSIVE_MESSAGES_ERROR = "codex sent too many messages"


class ChatGptParser:
    def __init__(self, call: Call) -> None:
        self._call = call
        self.finished = False
        self._seen: dict[str, str] = {}

    def feed(self, line: str) -> str:
        """Read one `--json` event; return the agent message text it adds, if any."""
        event = json_event(line)
        if event is None:
            return ""

        kind = event.get("type")
        if kind in ("error", "turn.failed"):
            status = failure_status(event.get("error")) or failure_status(event)
            raise BrainError("codex failed", status)
        if kind == "turn.completed":
            read_codex_usage(self._call, event.get("usage"))
            self.finished = True
            return ""
        if kind not in ("item.updated", "item.completed"):
            return ""

        message = fields(event.get("item"))
        text = message.get("text")
        if message.get("type") != "agent_message" or not isinstance(text, str):
            return ""

        return self._message_delta(str(message.get("id") or ""), text)

    def _message_delta(self, message_id: str, text: str) -> str:
        previous = self._seen.get(message_id)
        if previous is None:
            if len(self._seen) >= MAX_TRACKED_MESSAGES:
                raise BrainError(EXCESSIVE_MESSAGES_ERROR)

            self._seen[message_id] = text

            return text

        if text == previous:
            return ""

        if not text.startswith(previous):
            raise BrainError(INCONSISTENT_MESSAGE_ERROR)

        self._seen[message_id] = text

        return text[len(previous):]


class ChatGptProvider(ProgramProvider):
    name = "chatgpt"

    def __init__(self, settings: ProgramSettings, which: Callable[..., str | None] = shutil.which,
                 runner: Runner = subprocess_runner, cwd: str | None = None, sees_content: bool | None = None):
        super().__init__(settings, which, runner, cwd, sees_content)

    def _with_settings(self, settings: ProgramSettings) -> ChatGptProvider:
        return ChatGptProvider(settings, which=self._which, runner=self._runner, cwd=self._cwd,
                               sees_content=self._sees_content)

    def brain(self) -> ProgramBrain:
        """The brain over the codex program, using the selected model and effort."""
        self._binary_path()

        return ProgramBrain(name=self.name, model=self._settings.model, arguments=self._arguments,
                            parser=ChatGptParser, runner=self._runner, cwd=self._working_directory(),
                            timeout_in_seconds=self._settings.timeout_in_seconds, sees_content=self._content(),
                            thinking_arguments=self._thinking_arguments if self._settings.thinking_effort else None)

    def _arguments(self, system: str, request: str) -> list[str]:
        return self._run_arguments(system, request, self._settings.effort)

    def _thinking_arguments(self, system: str, request: str) -> list[str]:
        return self._run_arguments(system, request, self._settings.thinking_effort)

    def _run_arguments(self, system: str, request: str, effort: str) -> list[str]:
        arguments = [self._binary_path(), "exec", *STRICT_FLAGS]
        if self._settings.model:
            arguments += ["-m", self._settings.model]
        if effort:
            arguments += ["-c", f'model_reasoning_effort="{effort}"']
        arguments += ["-c", "instructions=" + json.dumps(system), request]

        return arguments
