from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from ..actions import ParseError, parse_line
from ..lang import ROOT
from . import wire
from .enums import Mode
from .facade import ActionResult, Facade
from .tasks import TaskRecord

OBSERVE_TOOL = "freefall_observe"
RUN_TASK_TOOL = "freefall_run_task"
TASK_STATUS_TOOL = "freefall_task_status"
TASKS_TOOL = "freefall_tasks"
ACT_TOOL = "freefall_act"
JUDGE_TOOL = "freefall_judge"
STOP_TOOL = "freefall_stop"
SET_MODE_TOOL = "freefall_set_mode"

TOOL_ORDER = (OBSERVE_TOOL, RUN_TASK_TOOL, TASK_STATUS_TOOL, TASKS_TOOL,
              ACT_TOOL, JUDGE_TOOL, STOP_TOOL, SET_MODE_TOOL)

_MODES = tuple(mode.value for mode in Mode)
_PROMPTS = Path(ROOT, "data", "prompts", "mcp.yaml")


@dataclass(frozen=True)
class TextBlock:
    text: str

    def as_object(self) -> dict:
        """This block as the JSON-RPC content object a client reads."""
        return {"type": "text", "text": self.text}


@dataclass(frozen=True)
class ImageBlock:
    data: str
    mime_type: str

    def as_object(self) -> dict:
        """This block as the base64 image content object a client reads."""
        return {"type": "image", "data": self.data, "mimeType": self.mime_type}


@dataclass(frozen=True)
class ToolResult:
    blocks: tuple[TextBlock | ImageBlock, ...]
    is_error: bool = False

    def as_object(self) -> dict:
        """This result as the object a tools/call answers with."""
        return {"content": [block.as_object() for block in self.blocks], "isError": self.is_error}


class ToolTable:
    def __init__(self, facade: Facade, descriptions: dict[str, str]) -> None:
        self._facade = facade
        self._descriptions = descriptions

    def descriptions(self) -> list[dict]:
        """The tool list a client reads: name, description and input schema."""
        return [{"name": name, "description": self._descriptions[name], "inputSchema": _SCHEMAS[name]}
                for name in TOOL_ORDER]

    def call(self, parameters: object) -> dict:
        """Run one tools/call and return its result object."""
        name, arguments = _read_call(parameters)
        handler = _HANDLERS.get(name)
        if handler is None:
            raise wire.RpcError(wire.INVALID_PARAMS, f"unknown tool: {name}")
        return handler(self._facade, arguments).as_object()


def build_tools(facade: Facade) -> ToolTable:
    """The tool table for one facade, with descriptions from data/prompts/mcp.yaml."""
    return ToolTable(facade, _descriptions())


def tool_name(parameters: object) -> str:
    """The tool named by tools/call parameters, or "" when they name none."""
    if not isinstance(parameters, dict):
        return ""
    name = parameters.get("name")
    return name if isinstance(name, str) else ""


def _read_call(parameters: object) -> tuple[str, dict]:
    if not isinstance(parameters, dict):
        raise wire.RpcError(wire.INVALID_PARAMS, "tools/call needs an object of parameters")
    name = parameters.get("name")
    if not isinstance(name, str) or not name:
        raise wire.RpcError(wire.INVALID_PARAMS, 'tools/call needs a tool "name"')
    arguments = parameters.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise wire.RpcError(wire.INVALID_PARAMS, '"arguments" must be an object')
    return name, arguments


def _only(arguments: dict, allowed: frozenset[str]) -> None:
    unknown = next((name for name in arguments if name not in allowed), None)
    if unknown is not None:
        raise wire.RpcError(wire.INVALID_PARAMS, f"unknown argument: {unknown}")


def _required_text(arguments: dict, name: str) -> str:
    value = arguments.get(name)
    if not isinstance(value, str) or not value:
        raise wire.RpcError(wire.INVALID_PARAMS, f'"{name}" must be a non-empty string')
    return value


def _optional_language(arguments: dict) -> str:
    value = arguments.get("language", "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise wire.RpcError(wire.INVALID_PARAMS, '"language" must be a string')
    return value


def _observe(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"include_picture"}))
    include_picture = arguments.get("include_picture", False)
    if not isinstance(include_picture, bool):
        raise wire.RpcError(wire.INVALID_PARAMS, '"include_picture" must be a boolean')
    observation = facade.observe(include_picture)
    blocks: list[TextBlock | ImageBlock] = [TextBlock(observation.text)]
    if observation.picture:
        blocks.append(ImageBlock(base64.b64encode(observation.picture).decode("ascii"), "image/jpeg"))
    return ToolResult(tuple(blocks))


def _run_task(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"text", "language"}))
    identifier = facade.run_task(_required_text(arguments, "text"), _optional_language(arguments))
    return ToolResult((TextBlock(identifier),))


def _task_status(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"id"}))
    identifier = _required_text(arguments, "id")
    record = facade.task_status(identifier)
    if record is None:
        return ToolResult((TextBlock(f"no task with id {identifier}"),), is_error=True)
    return ToolResult((TextBlock(_task_line(record)),))


def _tasks(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset())
    records = facade.tasks()
    if not records:
        return ToolResult((TextBlock("no tasks"),))
    return ToolResult((TextBlock("\n".join(_task_line(record) for record in records)),))


def _act(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"lines", "language"}))
    lines = arguments.get("lines")
    if not isinstance(lines, list) or not lines or not all(isinstance(line, str) for line in lines):
        raise wire.RpcError(wire.INVALID_PARAMS, '"lines" must be a non-empty array of strings')
    language = _optional_language(arguments)
    outcomes: list[str] = []

    for line in lines:
        try:
            action = parse_line(line)
        except ParseError as error:
            outcomes.append(f"invalid: {line} ({error})")

            return ToolResult((TextBlock("\n".join(outcomes)),), is_error=True)

        if action is None:
            continue

        outcome = facade.act(action, language)
        outcomes.append(_outcome_line(outcome))
        if not outcome.is_ok:
            return ToolResult((TextBlock("\n".join(outcomes)),), is_error=True)

    return ToolResult((TextBlock("\n".join(outcomes) or "no action lines"),))


def _judge(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"question", "language"}))
    question = _required_text(arguments, "question")
    return ToolResult((TextBlock(facade.judge(question, _optional_language(arguments))),))


def _stop(facade: Facade, arguments: dict) -> ToolResult:
    facade.stop()      # a stop is never rejected for a stray argument: it has to reach the task
    return ToolResult((TextBlock("stopped"),))


def _set_mode(facade: Facade, arguments: dict) -> ToolResult:
    _only(arguments, frozenset({"mode"}))
    mode = _required_text(arguments, "mode")
    if mode not in _MODES:
        raise wire.RpcError(wire.INVALID_PARAMS, f'"mode" must be one of {", ".join(_MODES)}')
    facade.set_mode(mode)
    return ToolResult((TextBlock(f"mode is {mode}"),))


def _task_line(record: TaskRecord) -> str:
    line = f"{record.identifier} {record.status}"
    return f"{line}: {record.result}" if record.result else line


def _outcome_line(outcome: ActionResult) -> str:
    parts = [outcome.status, outcome.line]
    if outcome.detail:
        parts.append(outcome.detail)
    return " ".join(parts)


_HANDLERS: dict[str, Callable[[Facade, dict], ToolResult]] = {
    OBSERVE_TOOL: _observe,
    RUN_TASK_TOOL: _run_task,
    TASK_STATUS_TOOL: _task_status,
    TASKS_TOOL: _tasks,
    ACT_TOOL: _act,
    JUDGE_TOOL: _judge,
    STOP_TOOL: _stop,
    SET_MODE_TOOL: _set_mode,
}


def _object(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def _string(description: str) -> dict:
    return {"type": "string", "description": description}


_LANGUAGE = _string("The language of the request as a pack code in data/lang, or auto to detect it.")

_SCHEMAS: dict[str, dict] = {
    OBSERVE_TOOL: _object({
        "include_picture": {"type": "boolean", "description": "Also return a picture of the window as an image block."},
    }),
    RUN_TASK_TOOL: _object({"text": _string("The task, written the way it would be spoken."), "language": _LANGUAGE},
                           ("text",)),
    TASK_STATUS_TOOL: _object({"id": _string("The identifier a task was started with.")}, ("id",)),
    TASKS_TOOL: _object({}),
    ACT_TOOL: _object({
        "lines": {"type": "array", "items": {"type": "string"},
                  "description": "Action lines, exactly as the voice loop writes them."},
        "language": _LANGUAGE,
    }, ("lines",)),
    JUDGE_TOOL: _object({"question": _string("A yes or no question about what is on screen."), "language": _LANGUAGE},
                        ("question",)),
    STOP_TOOL: _object({}),
    SET_MODE_TOOL: _object({
        "mode": {"type": "string", "enum": list(_MODES),
                 "description": "act runs actions, guide only describes them, dry-run checks them without acting."},
    }, ("mode",)),
}


@cache
def _descriptions() -> dict[str, str]:
    raw = yaml.safe_load(_PROMPTS.read_text(encoding="utf-8")) or {}
    tools = raw.get("tools") or {}
    descriptions: dict[str, str] = {}
    for name in TOOL_ORDER:
        entry = tools.get(name)
        description = entry.get("description") if isinstance(entry, dict) else None
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"data/prompts/mcp.yaml needs a description for {name}")
        descriptions[name] = description.strip()
    return descriptions
