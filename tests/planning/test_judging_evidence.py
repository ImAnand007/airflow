from __future__ import annotations

from runtime.judging.evidence import RECENT_EFFECTS, EvidenceRequest, evidence_for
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


def test_a_long_task_keeps_room_for_the_screen_by_telling_only_what_its_latest_steps_did() -> None:
    report = Report(lang="en", transcript="play a game")
    report.actions = [{"line": f"press #{number}", "status": "done", "effect": f"effect {number};"}
                      for number in range(1, 21)]

    text = evidence_for(EvidenceRequest(report)).text

    assert "press #1 -> done\n" in text and "effect 20;" in text
    assert text.count("effect") == RECENT_EFFECTS
