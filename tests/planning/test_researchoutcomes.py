from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import httpx

from runtime.intelligence.feedback import ResearchResult, research_outcome
from runtime.intelligence.policy import Policy
from runtime.metrics import Store
from runtime.session import Report
from tests.planning.test_adaptive import Gateway, POLICY, SONNET, TERRA
from tests.planning.test_researchnote_session import PAGE_TEXT, Reader, ResearchSession

COMMAND = "Research bread on the web and write the results in a note in Apple Notes"
NOTE = "Bread\\n" + PAGE_TEXT["en"] + "\\nSource: https://example.com/bread"
FULL_NOTE = 'type "' + NOTE + '"'
PRIVATE = 'open_url "file:///private"'


class ScriptedGateway(Gateway):
    def __init__(self, path: Path, lines: list[str], policy: Policy = replace(POLICY, adaptive=True)) -> None:
        self.lines = iter(lines)
        super().__init__(path, policy)

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        line = next(self.lines, "done")
        event = json.dumps({"choices": [{"delta": {"content": line + "\n"}}]})

        return httpx.Response(200, text="data: " + event + "\n\ndata: [DONE]\n\n")


def read_outcomes(path: Path) -> list[tuple[str, str, int]]:
    with sqlite3.connect(path) as database:
        if not database.execute("SELECT 1 FROM sqlite_master WHERE name='route_outcomes'").fetchone():
            return []

        return database.execute("SELECT category, model, success FROM route_outcomes").fetchall()


def research_session(gateway: ScriptedGateway, *, hide_body: bool = False) -> ResearchSession:
    return ResearchSession(gateway.dispatch, Reader(PAGE_TEXT["en"]), hide_body=hide_body)


def successful_report() -> Report:
    report = Report(lang="en", transcript=COMMAND, finished=True)
    report.actions.append({"line": FULL_NOTE, "status": "done"})
    report.brain_calls.append({"model": TERRA, "route": "complex", "ms_total": 25.0, "cost_usd": None})

    return report


def test_a_proved_research_note_records_a_successful_complex_outcome(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ["read", 'open_app "Notes"', FULL_NOTE])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.finished and not report.error
    assert read_outcomes(path) == [("complex", TERRA, 1)]


def test_exhausted_public_invalid_planner_rejections_record_a_failure(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(
        path, ["done", "read", 'open_app "Notes"', "done", 'open_app "Notes"', "done"],
    )
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.error and not report.finished
    assert read_outcomes(path) == [("complex", TERRA, 0)]


def test_exhausted_rejections_after_the_upgrade_credit_the_final_recovery_phase(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ['open_url "https://example.com/"', "done", "done", "done"])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.error and not report.finished
    assert gateway.dispatch.primary.escalated is None
    assert read_outcomes(path) == [("recovery", SONNET, 0)]


def test_an_unverified_note_write_never_records_an_outcome(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ["read", 'open_app "Notes"', FULL_NOTE])
    session = research_session(gateway, hide_body=True)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.error and not report.finished
    assert read_outcomes(path) == []


def test_exhausted_rejections_without_execution_never_record_an_outcome(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ["done", "done", "done"])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.error and not report.finished
    assert read_outcomes(path) == []


def test_private_research_rejections_never_record_an_outcome(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ["read", 'open_app "Notes"', PRIVATE, PRIVATE, PRIVATE])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.error and not report.finished
    assert read_outcomes(path) == []


def test_a_proof_after_a_private_rejection_is_not_recorded(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, [PRIVATE, "read", 'open_app "Notes"', FULL_NOTE])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.finished and not report.error
    assert read_outcomes(path) == []


def test_stopped_or_refused_research_never_records_an_outcome() -> None:
    for field in ("stopped", "refused"):
        report = successful_report()
        setattr(report, field, True)

        assert research_outcome(ResearchResult(report, True, False)) is None


def test_research_learning_requires_adaptive_consent(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, ["read", 'open_app "Notes"', FULL_NOTE], replace(POLICY, adaptive=False))
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.finished and not report.error
    assert read_outcomes(path) == []


def test_research_outcomes_require_the_current_account(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    gateway = ScriptedGateway(path, [])
    gateway.dispatch.controls = replace(gateway.dispatch.controls, current=lambda: False)

    gateway.dispatch.record_research_outcome(ResearchResult(successful_report(), True, False))
    gateway.close()

    assert read_outcomes(path) == []


def test_research_learning_respects_paused_usage_recording(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(False)
    gateway = ScriptedGateway(path, ["read", 'open_app "Notes"', FULL_NOTE])
    session = research_session(gateway)

    report = session.handle(COMMAND, "en")
    gateway.close()

    assert report.finished and not report.error
    assert read_outcomes(path) == []
