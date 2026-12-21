from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

from runtime import diagnosticmarker, diagnostics
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import Report

NOW = 1_700_000_000.0
RUN_PATTERN = re.compile(r"^[0-9a-f]{16}$")
ROW_KEYS = {"time", "event", "run", "turn", "step", "elapsed_ms", "verb", "status", "reason"}


class FakeClock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def write_marker(folder: Path, now: float = NOW, mode: int = 0o600, contents: str = "") -> None:
    marker = folder / diagnosticmarker.MARKER_NAME
    marker.write_text(contents, encoding="utf-8")
    marker.chmod(mode)
    os.utime(marker, (now, now))


def read_events(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class FakePlanner:
    cloud = False

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class RecordingExecutor:
    dry_run = True

    def __init__(self, debug_path: Path | None = None, clock: FakeClock | None = None,
                 advance_seconds: float = 0.0) -> None:
        self.stop = StopFlag()
        self.debug_path = debug_path
        self.clock = clock
        self.advance_seconds = advance_seconds
        self.events_at_run: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        if self.debug_path is not None and self.debug_path.exists():
            self.events_at_run = [str(row["event"]) for row in read_events(self.debug_path)]
        if self.clock is not None:
            self.clock.now += self.advance_seconds

        return Result(DONE, action.line())


class RejectingVisual:
    def __init__(self, reason: str) -> None:
        self.reason = reason

    def arm(self, snapshot: Snapshot, watches: object = None) -> None:
        pass

    def confirmed(self, action: Action, snapshot: Snapshot, origin: object, read: object) -> Snapshot | None:
        return None

    def close(self) -> None:
        pass


class CheckingVisual:
    def __init__(self, debug_path: Path) -> None:
        self.debug_path = debug_path
        self.events_at_confirmed: list[str] = []

    def arm(self, snapshot: Snapshot, watches: object = None) -> None:
        pass

    def confirmed(self, action: Action, snapshot: Snapshot, origin: object, read: object) -> Snapshot | None:
        if self.debug_path.exists():
            self.events_at_confirmed = [str(row["event"]) for row in read_events(self.debug_path)]
        return snapshot

    def close(self) -> None:
        pass


class TracedSession(Session):
    def __init__(self, brain: FakePlanner, executor: RecordingExecutor, log_path: Path, clock: FakeClock) -> None:
        reader = SimpleNamespace(pump=lambda *_: None)
        super().__init__(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self._trace_path = str(log_path)
        self._clock = clock

    def debug_trace(self, log_path: str) -> diagnostics.DebugTrace:
        return diagnostics.trace_for(self._trace_path, clock=self._clock)

    def _read_front(self, heard: object = None) -> Snapshot:
        return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1},
                        elements=[Element(1, "AXButton", "button", "Ok", handle="h")])

    def _window_only(self) -> Snapshot:
        return self._read_front()

    def _write(self, report: Report) -> None:
        pass


def build_session(folder: Path, replies: list[str], clock: FakeClock,
                  executor: RecordingExecutor | None = None) -> TracedSession:
    return TracedSession(FakePlanner(replies), executor or RecordingExecutor(),
                         folder / "session.jsonl", clock)
