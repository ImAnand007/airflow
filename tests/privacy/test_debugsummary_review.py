from __future__ import annotations

from tools.debug.summary import project


def test_decisions_projection_keeps_point_route() -> None:
    projected = project("decisions", {"time": 1.0, "route": "point"})

    assert projected is not None and projected["route"] == "point"


def test_session_error_category_rejects_malformed_runtime_error_text() -> None:
    malformed = (
        "no action in progress",
        "no action in three rounds",
        "the request reached its time limit",
        "the request reached its cost limit",
        "the reply could not be shown",
        "nothing was done without reason",
    )

    for error in malformed:
        projected = project("session", {"time": 1.0, "error": error})

        assert projected is not None and projected["error"] == "unknown"


def test_session_key_projection_validates_the_full_line_before_accepting_it() -> None:
    padded_line = "key delete" + " " * 300 + "extra"
    row = {"time": 1.0, "actions": [
        {"line": padded_line, "status": "done"},
        {"line": "key delete", "status": "done"},
    ]}

    actions = project("session", row)["actions"]

    assert "key" not in actions[0]
    assert actions[1]["key"] == "delete"


def test_session_marks_call_totals_partial_when_the_call_list_is_bounded() -> None:
    calls = [{"ms_total": 1.0} for _ in range(200)]
    calls.append({"picture_omitted": True, "cut": True, "elements_dropped": 4, "elements_sent": 10})
    row = {"time": 1.0, "brain_calls": calls}

    projected = project("session", row)

    assert projected is not None and projected["call_count"] == 201
    assert len(projected["brain_calls"]) == 200
    assert projected["totals_partial"] is True
    assert projected["picture_omitted"] == 0 and projected["elements_dropped"] == 0


def test_session_marks_call_totals_complete_within_the_bound() -> None:
    row = {"time": 1.0, "brain_calls": [{"picture_omitted": True, "elements_dropped": 4}]}

    projected = project("session", row)

    assert projected is not None and projected["totals_partial"] is False
    assert projected["picture_omitted"] == 1 and projected["elements_dropped"] == 4
