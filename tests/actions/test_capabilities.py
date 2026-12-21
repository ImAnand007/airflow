from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import yaml

from runtime import capabilities
from runtime.capabilities import BackgroundOperation, Support

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CAPABILITIES_PATH = os.path.join(ROOT, "data", "capabilities.yaml")
LOGIC_PATH = os.path.join(ROOT, "runtime", "capabilities.py")
BUNDLE_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+){2,}$")


def _string_literals(source: str) -> list[str]:
    tree = ast.parse(source)
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def _document() -> dict:
    return yaml.safe_load(Path(CAPABILITIES_PATH).read_text(encoding="utf-8")) or {}


def test_the_logic_module_names_no_bundle_identifier() -> None:
    literals = _string_literals(Path(LOGIC_PATH).read_text(encoding="utf-8"))

    offenders = [text for text in literals if BUNDLE_IDENTIFIER.match(text)]

    assert offenders == []


def test_every_operation_in_the_data_file_is_known() -> None:
    known = {operation.value for operation in BackgroundOperation}

    for entries in _document().values():
        assert isinstance(entries, list)
        for name in entries:
            assert name in known


def test_an_app_in_the_data_file_is_observed_for_the_operations_it_lists() -> None:
    for bundle_id, names in _document().items():
        for name in names:
            assert capabilities.support(bundle_id, BackgroundOperation(name)) is Support.OBSERVED


def test_an_app_absent_from_the_data_file_is_unknown_for_every_operation() -> None:
    for operation in BackgroundOperation:
        assert capabilities.support("example.invalid.absent", operation) is Support.UNKNOWN
