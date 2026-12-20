from __future__ import annotations

from dataclasses import replace

from runtime.result import DONE, FAILED, NOOP
from runtime.run_history import ActionRecord, RunConditions, collect_run_lines, is_clean_request

SAFARI = 'open_app "Safari"'
SCROLL = "scroll down"


def conditions() -> RunConditions:
    return RunConditions(
        complete=True,
        fired={},
        acted={},
        risky=False,
        error="",
        refused=False,
        misfires=[],
    )


def action(line: str, status: str = DONE, *, risk: str | None = None, t: float = 0.0) -> ActionRecord:
    return {"line": line, "status": status, "risk": risk, "t": t}


def test_a_complete_request_is_clean() -> None:
    assert is_clean_request(conditions())


def test_a_direct_clause_that_did_not_act_is_ignored() -> None:
    fired = {0: SAFARI}
    acted = {0: False}

    assert is_clean_request(replace(conditions(), fired=fired, acted=acted))


def test_a_brain_clause_that_did_not_act_is_not_clean() -> None:
    fired = {0: "@brain", 1: SAFARI}
    acted = {0: False, 1: True}

    assert not is_clean_request(replace(conditions(), fired=fired, acted=acted))


def test_a_request_that_did_not_run_whole_is_not_clean() -> None:
    assert not is_clean_request(replace(conditions(), complete=False))


def test_a_risky_request_is_not_clean() -> None:
    assert not is_clean_request(replace(conditions(), risky=True))


def test_a_failed_request_is_not_clean() -> None:
    assert not is_clean_request(replace(conditions(), error="the action failed"))


def test_a_refused_request_is_not_clean() -> None:
    assert not is_clean_request(replace(conditions(), refused=True))


def test_a_request_with_a_misfire_is_not_clean() -> None:
    assert not is_clean_request(replace(conditions(), misfires=["@brain abrí notas"]))


def test_collected_lines_follow_action_times_and_keep_ties_in_report_order() -> None:
    actions = [action(SCROLL, t=5.0), action(SAFARI, t=1.0), action("window left", t=5.0)]

    collected = collect_run_lines(actions, True)

    assert collected.lines == (SAFARI, SCROLL, "window left")


def test_noop_and_skipped_actions_are_omitted_without_making_the_run_unclean() -> None:
    actions = [
        action(SAFARI),
        action("press #5", NOOP, t=1.0),
        action("key cmd+q", "skipped", t=2.0),
        action(SCROLL, t=3.0),
    ]

    collected = collect_run_lines(actions, True)

    assert collected.lines == (SAFARI, SCROLL)
    assert not collected.has_ids
    assert collected.is_clean


def test_a_failed_action_is_omitted_and_makes_the_run_unclean() -> None:
    actions = [action(SAFARI), action(SCROLL, FAILED, t=1.0)]

    collected = collect_run_lines(actions, True)

    assert collected.lines == (SAFARI,)
    assert not collected.is_clean


def test_a_risky_done_action_is_kept_but_the_run_is_unclean() -> None:
    actions = [action(SAFARI, risk="pay")]

    collected = collect_run_lines(actions, True)

    assert collected.lines == (SAFARI,)
    assert not collected.is_clean


def test_a_risky_action_without_a_line_does_not_make_the_run_unclean() -> None:
    actions = [{"line": "", "status": DONE, "risk": "pay", "t": 0.0}]

    collected = collect_run_lines(actions, True)

    assert collected.lines == ()
    assert collected.is_clean


def test_a_done_press_line_marks_the_run_as_targeting_an_id() -> None:
    collected = collect_run_lines([action("press #5")], True)

    assert collected.lines == ("press #5",)
    assert collected.has_ids
    assert collected.is_clean


def test_a_failed_press_line_is_not_marked_as_targeting_an_id() -> None:
    collected = collect_run_lines([action("press #5", FAILED)], True)

    assert collected.lines == ()
    assert not collected.has_ids
    assert not collected.is_clean


def test_a_hash_inside_quoted_text_is_not_an_element_id() -> None:
    collected = collect_run_lines([action('type "#not-an-id"')], True)

    assert collected.lines == ('type "#not-an-id"',)
    assert not collected.has_ids
    assert collected.is_clean


def test_a_missing_planner_result_cannot_be_repeated_as_success() -> None:
    assert not is_clean_request(replace(conditions(), fired={0: "@brain"}))
