from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_task_runner_has_no_class_docstring() -> None:
    source = (ROOT / "runtime/realtime/task.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    protocol = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "TaskRunner")

    assert ast.get_docstring(protocol) is None


def test_agent_does_not_store_the_unused_screen_changed_flag() -> None:
    source = (ROOT / "runtime/realtime/agent.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    attributes = [node.attr for node in ast.walk(module) if isinstance(node, ast.Attribute)]

    assert "_screen_changed" not in attributes
