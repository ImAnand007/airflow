from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import session as S
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session


PERSONAL_LABEL = "Mensaje de Ana sobre la cirugía"


class FakeBrain:
    cloud = False

    def __init__(self) -> None:
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.last = Call(provider="fake", model="fake")

        yield from parse("press #1\ndone")


class FakeExecutor:
    def __init__(self) -> None:
        self.stop, self.dry_run = StopFlag(), True

    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        return Result(DONE, action.line(), label=PERSONAL_LABEL, app="Notes")


class FakeReader:
    def pump(self, seconds: float) -> None:
        pass


def _run_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[S.Report, list[dict]]:
    snapshot = Snapshot(
        app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1},
        elements=[Element(1, "AXButton", "button", PERSONAL_LABEL, handle="h")],
    )
    log = tmp_path / "session.jsonl"
    monkeypatch.setattr(S, "LOG", str(log))
    session = Session(FakeBrain(), FakeExecutor(), FakeReader(), log=lambda *_: None)
    report = session.handle("apretá el botón", "es", first_snap=snapshot)
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    return report, rows


def test_default_log_omits_touched_element_label(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("FREEFALL_LOG", raising=False)
    monkeypatch.delenv("CHE_LOG", raising=False)

    report, rows = _run_session(monkeypatch, tmp_path)

    raw = (tmp_path / "session.jsonl").read_text(encoding="utf-8")
    assert PERSONAL_LABEL not in raw
    assert "label" not in rows[0]["actions"][0]
    assert report.actions[0]["label"] == PERSONAL_LABEL


def test_full_log_keeps_touched_element_label_when_explicitly_requested(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FREEFALL_LOG", "full")

    report, rows = _run_session(monkeypatch, tmp_path)

    assert rows[0]["transcript"] == "apretá el botón"
    assert rows[0]["actions"][0]["label"] == PERSONAL_LABEL
    assert report.actions[0]["label"] == PERSONAL_LABEL
