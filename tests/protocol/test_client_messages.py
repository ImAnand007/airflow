from __future__ import annotations

import ast
import re
import threading
from pathlib import Path

from runtime import wire
from runtime.listener_health import ListenerStopping
from runtime.service import Service
from tests.support.server_harness import Harness

ROOT = Path(__file__).resolve().parents[2]
TRANSLATIONS = ROOT / "clients" / "macos" / "Sources" / "FreefallUI" / "Failures.swift"
OPENING = re.compile(r'^        "([a-z][^"]+)":', re.MULTILINE)


class StillStopping(Service):
    def build(self) -> None:
        """Need no models: the listener under test never opens the microphone."""


def _core_texts() -> set[str]:
    trees = (ast.parse(path.read_text(encoding="utf-8")) for path in (ROOT / "runtime").rglob("*.py"))
    return {node.value for tree in trees for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)}


def test_a_start_while_the_last_listener_ends_names_that_reason() -> None:
    ended = threading.Event()
    service = StillStopping(overlay=False)
    service._thread = threading.Thread(target=ended.wait, daemon=True)
    service._thread.start()
    service._halt.set()

    with Harness(lambda **_: service) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        error = harness.records.wait_for(lambda record: isinstance(record, wire.Error))
        ended.set()

    assert error == wire.Error(ListenerStopping.__name__, False)
    assert f'"{ListenerStopping.__name__}"' in TRANSLATIONS.read_text(encoding="utf-8")


def test_every_message_the_client_translates_is_still_one_the_core_writes() -> None:
    openings = OPENING.findall(TRANSLATIONS.read_text(encoding="utf-8"))
    texts = _core_texts()

    assert len(openings) > 30
    assert [opening for opening in openings if not any(text.startswith(opening) for text in texts)] == []
