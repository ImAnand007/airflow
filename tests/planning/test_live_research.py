from pathlib import Path

import pytest

from runtime.actions import Action
from runtime.snapshot import Element, Snapshot
from runtime.sessionfront import SessionFront
from tests.planning.test_live_planner import make_planner
from tests.planning.test_researchnote_session import COMMANDS, FULL_NOTE, PAGE_TEXT, TITLE, Reader, ResearchSession


@pytest.mark.parametrize("language, command", COMMANDS)
@pytest.mark.parametrize("hide_body", [True, False])
def test_live_research_reuses_one_socket_and_checks_the_actual_note(
    tmp_path: Path, language: str, command: str, hide_body: bool
) -> None:
    planner, connector, measurement = make_planner(tmp_path, [
        "read", 'open_app "Notes"', f'type "{FULL_NOTE[language]}"',
    ])
    reader = Reader(TITLE[language] + "\n" + PAGE_TEXT[language])
    session = ResearchSession(planner, reader, hide_body=hide_body)

    report = session.handle(command, language)

    assert report.finished is not hide_body
    assert bool(report.error) is hide_body
    assert len(connector.sockets) == 1
    assert connector.socket.closed
    assert measurement.sent_count == 3
    assert [action.verb for action in session.hands.ran] == ["open_app", "type"]
    assert connector.socket.transcript.count('"event_type":"function_result"') == 2
    assert "input.audio" not in connector.socket.transcript and "input.video" not in connector.socket.transcript
    assert all(event.first_line_ms is not None for event in measurement.events)


def test_an_implicit_secure_target_is_private_for_research_learning() -> None:
    field = Element(1, "AXTextField", "textfield", "", focused=True, secure=True)
    snapshot = Snapshot(app={}, elements=[field])

    assert SessionFront._is_private_research_action(Action("type", text="example"), snapshot)
