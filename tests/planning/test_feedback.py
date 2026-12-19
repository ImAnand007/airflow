from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path
from threading import Event

import httpx
import pytest
from tests.planning.test_adaptive import Gateway, POLICY, SONNET, TERRA
from tests.planning.test_escalation import Replay, Worker

from runtime.measurement import Measurement
from runtime.metrics import Event as Metric
from runtime.metrics import Store
from runtime.progress.tracker import UNVERIFIED


class Responses(Gateway):
    def __init__(self, path: Path, lines: list[str]) -> None:
        self.lines = iter(lines)
        super().__init__(path, replace(POLICY, adaptive=True))

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Return one synthetic action per planner turn."""
        self.requests.append(request)
        line = next(self.lines, "done")
        message = 'data: {"choices":[{"delta":{"content":"' + line + '\\n"}}]}\n\n'
        return httpx.Response(200, text=message + "data: [DONE]\n\n")


def read_outcomes(path: Path) -> list[tuple[str, str, int]]:
    """Return only routing labels and verified results."""
    with sqlite3.connect(path) as database:
        if not database.execute("SELECT 1 FROM sqlite_master WHERE name='route_outcomes'").fetchone():
            return []

        return database.execute("SELECT category, model, success FROM route_outcomes").fetchall()


def test_the_final_planner_gets_credit_only_for_an_observed_goal(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = Responses(path, ["press #1", "press #1", "press #2"])
    session = Replay([["Start"], ["Start"], ["Start"], ["Orchid"]], [], brain=gateway.dispatch)

    report = session.handle("press until you see Orchid", "en")
    gateway.close()

    assert report.finished and not report.error
    assert [call["model"] for call in report.brain_calls] == [TERRA, TERRA, SONNET]
    assert read_outcomes(path) == [("recovery", SONNET, 1)]
    assert b"Orchid" not in path.read_bytes()


@pytest.mark.parametrize("refused", [True, False])
def test_refusal_or_an_unverified_done_never_counts_as_success(tmp_path: Path, refused: bool) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = Responses(path, ["press #1", "done"])
    worker = Worker(refuse_on=1 if refused else None)
    session = Replay([["Start"], ["Changed"]], [], worker, gateway.dispatch)

    session.handle("replace the heading", "en")
    gateway.close()

    assert read_outcomes(path) == []


def test_unverified_effect_is_recorded_as_failure(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = Responses(path, ["press #1", "done"])
    session = Replay([["Start"]], [], brain=gateway.dispatch)

    report = session.handle("replace the heading", "en")
    gateway.close()

    assert report.error == UNVERIFIED
    assert read_outcomes(path) == [("complex", TERRA, 0)]


def test_first_verified_outcome_waits_for_database_initialization(tmp_path: Path) -> None:
    release = Event()

    class DelayedStore(Store):
        def record(self, event: Metric) -> bool:
            """Let the planner finish before the model record creates its database."""
            release.wait(timeout=5)
            return super().record(event)

    path = tmp_path / "usage"
    gateway = Responses(path, ["press #1"])
    gateway.measurement.close()
    gateway.measurement = Measurement(DelayedStore(path))
    gateway.dispatch.controls = replace(gateway.dispatch.controls, measurement=gateway.measurement)
    session = Replay([["Start"], ["Orchid"]], [], brain=gateway.dispatch)

    try:
        session.handle("press until you see Orchid", "en")
    finally:
        release.set()
        gateway.close()

    assert read_outcomes(path) == [("complex", TERRA, 1)]
