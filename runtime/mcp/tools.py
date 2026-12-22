from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import yaml

from ..lang import ROOT
from ..recall.access import untrusted
from . import wire
from .arguments import only, optional_language, read_call, required_text
from .batch import act
from .blocks import TextBlock, ToolResult
from .cancellation import CancellationMark
from .enums import Mode
from .facade import Facade
from .names import (ACT_TOOL, JUDGE_TOOL, OBSERVE_TOOL, RUN_TASK_TOOL, SET_MODE_TOOL, STOP_TOOL, TASKS_TOOL,
                    TASK_STATUS_TOOL, TOOL_ORDER)
from .observation import observe
from .schema import SCHEMAS
from .tasks import TaskRecord

_MODES = tuple(mode.value for mode in Mode)
_PROMPTS = Path(ROOT, "data", "prompts", "mcp.yaml")


class ToolTable:
    def __init__(self, facade: Facade, descriptions: dict[str, str]) -> None:
        self._facade = facade
        self._descriptions = descriptions

    def descriptions(self) -> list[dict]:
        """The tool list a client reads: name, description and input schema."""
        return [{"name": name, "description": self._descriptions[name], "inputSchema": SCHEMAS[name]}
                for name in TOOL_ORDER]

    def arrive(self) -> CancellationMark:
        """Mark when a request arrived, before it waits for its turn."""
        return self._facade.arrive()

    def call(self, parameters: object, arrival: CancellationMark | None = None) -> dict:
        """Run one tools/call and return its result object; `arrival` is now when omitted."""
        name, arguments = read_call(parameters)
        if name not in _HANDLERS and name not in _STOPPABLE_HANDLERS:
            raise wire.RpcError(wire.INVALID_PARAMS, f"unknown tool: {name}")

        with untrusted():
            if name in _HANDLERS:
                return _HANDLERS[name](self._facade, arguments).as_object()

            mark = self.arrive() if arrival is None else arrival
            return _STOPPABLE_HANDLERS[name](self._facade, arguments, mark).as_object()


def build_tools(facade: Facade) -> ToolTable:
    """The tool table for one facade, with descriptions from data/prompts/mcp.yaml."""
    return ToolTable(facade, _descriptions())


def tool_name(parameters: object) -> str:
    """The tool named by tools/call parameters, or "" when they name none."""
    if not isinstance(parameters, dict):
        return ""
    name = parameters.get("name")
    return name if isinstance(name, str) else ""


def _act(facade: Facade, arguments: dict, arrival: CancellationMark) -> ToolResult:
    facade.resume(arrival)
    return act(facade, arguments)


def _run_task(facade: Facade, arguments: dict, arrival: CancellationMark) -> ToolResult:
    only(arguments, frozenset({"text", "language"}))
    identifier = facade.run_task(required_text(arguments, "text"), optional_language(arguments), arrival)
    return ToolResult((TextBlock(identifier),))


def _task_status(facade: Facade, arguments: dict) -> ToolResult:
    only(arguments, frozenset({"id"}))
    identifier = required_text(arguments, "id")
    record = facade.task_status(identifier)
    if record is None:
        return ToolResult((TextBlock(f"no task with id {identifier}"),), is_error=True)
    return ToolResult((TextBlock(_task_line(record)),))


def _tasks(facade: Facade, arguments: dict) -> ToolResult:
    only(arguments, frozenset())
    records = facade.tasks()
    if not records:
        return ToolResult((TextBlock("no tasks"),))
    return ToolResult((TextBlock("\n".join(_task_line(record) for record in records)),))


def _judge(facade: Facade, arguments: dict, arrival: CancellationMark) -> ToolResult:
    only(arguments, frozenset({"question", "language"}))
    question = required_text(arguments, "question")
    return ToolResult((TextBlock(facade.judge(question, optional_language(arguments), arrival)),))


def _stop(facade: Facade, arguments: dict) -> ToolResult:
    facade.stop()      # a stop is never rejected for a stray argument: it has to reach the task
    return ToolResult((TextBlock("stopped"),))


def _set_mode(facade: Facade, arguments: dict) -> ToolResult:
    only(arguments, frozenset({"mode"}))
    mode = required_text(arguments, "mode")
    if mode not in _MODES:
        raise wire.RpcError(wire.INVALID_PARAMS, f'"mode" must be one of {", ".join(_MODES)}')
    facade.set_mode(mode)
    return ToolResult((TextBlock(f"mode is {mode}"),))


def _task_line(record: TaskRecord) -> str:
    line = f"{record.identifier} {record.status}"
    return f"{line}: {record.result}" if record.result else line


_HANDLERS: dict[str, Callable[[Facade, dict], ToolResult]] = {
    OBSERVE_TOOL: observe,
    TASK_STATUS_TOOL: _task_status,
    TASKS_TOOL: _tasks,
    STOP_TOOL: _stop,
    SET_MODE_TOOL: _set_mode,
}
_STOPPABLE_HANDLERS: dict[str, Callable[[Facade, dict, CancellationMark], ToolResult]] = {
    ACT_TOOL: _act,
    RUN_TASK_TOOL: _run_task,
    JUDGE_TOOL: _judge,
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
