from __future__ import annotations

from runtime.judging.evidence import EvidenceRequest, evidence_for
from runtime.session_types import Report


def test_an_action_that_named_an_element_carries_its_label_and_kind() -> None:
    report = Report(lang="en", transcript="play a game")
    report.actions.append({"line": "press #3", "status": "done", "kind": "button", "label": "Add tile"})

    evidence = evidence_for(EvidenceRequest(report))

    assert 'press #3 -> done (button "Add tile")' in evidence.text


def test_an_action_with_no_element_stays_a_plain_line() -> None:
    report = Report(lang="en", transcript="play a game")
    report.actions.append({"line": "key cmd+l", "status": "done"})

    evidence = evidence_for(EvidenceRequest(report))

    assert "key cmd+l -> done" in evidence.text


def test_a_quote_in_a_label_cannot_break_out_of_its_line() -> None:
    report = Report(lang="en", transcript="play a game")
    report.actions.append({"line": "press #3", "status": "done", "kind": "button", "label": 'a"b'})

    evidence = evidence_for(EvidenceRequest(report))

    assert 'press #3 -> done (button "a\\"b")' in evidence.text
