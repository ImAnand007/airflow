from dataclasses import replace

import pytest

from runtime import lang
from runtime.actions import parse_line
from runtime.longtask import AutomaticTurns
from runtime.progress.tracker import Progress, UNVERIFIED
from runtime.session_types import Report
from runtime.snapshot import Snapshot
from tests.planning.test_longtask import BoardSession, Planner, board


class ReadoutSession(BoardSession):
    both = False

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        count = len(self.ex.ran)
        snapshot.texts = [f"Counter: {count if self.both else 0}", f"Offset: {count}"]

        return snapshot


@pytest.mark.parametrize("code", lang.available())
def test_ask_which_value_to_follow_before_repeating_an_ambiguous_press(code: str) -> None:
    session = ReadoutSession(Planner(["press #1"] * 20 + ["done"]))
    report = session.handle("Orion", code, max_rounds=AutomaticTurns(16))

    assert not report.finished and report.error == UNVERIFIED
    assert session.ex.ran == ["press #1"]
    assert report.answer and report.answer == lang.document(code)["readout_question"]
    assert "Offset" not in report.answer and "Counter" not in report.answer


@pytest.mark.parametrize("command", ["adjust offset", "OFFSET", "Offset!"])
def test_the_requested_readout_can_advance_by_itself(command: str) -> None:
    session = ReadoutSession(Planner(["press #1"] * 20 + ["done"]))
    report = session.handle(command, "en", max_rounds=AutomaticTurns(16))

    assert report.finished and len(session.ex.ran) == 20


@pytest.mark.parametrize("command", ["adjust counter", "offsets", "counter and offset"])
def test_a_stationary_target_or_partial_name_cannot_establish_progress(command: str) -> None:
    session = ReadoutSession(Planner(["press #1", "press #1", "done"]))
    report = session.handle(command, "en")

    assert not report.finished and report.answer
    assert len(session.ex.ran) == 1


def test_an_explicit_goal_keeps_its_own_progress_checks() -> None:
    session = ReadoutSession(Planner(["press #1"] * 20 + ["done"]))
    report = session.handle("press until the counter reaches 20", "en", max_rounds=AutomaticTurns(16))

    assert not report.finished and not report.answer
    assert len(session.ex.ran) == 3


def test_both_readouts_and_real_control_changes_can_progress() -> None:
    session = ReadoutSession(Planner(["press #1"] * 20 + ["done"]))
    session.both = True
    report = session.handle("Orion", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and len(session.ex.ran) == 20


def test_a_different_action_or_a_single_press_does_not_need_clarification() -> None:
    for plan in (["press #1", "done"], ["press #1", "press #2", "done"]):
        session = ReadoutSession(Planner(plan))
        report = session.handle("Orion", "en")
        assert report.finished and not report.answer


def test_an_unrelated_wait_does_not_grant_another_press() -> None:
    session = ReadoutSession(Planner(["press #1", "wait", "press #1", "done"]), rounds=5)
    report = session.handle("Orion", "en")

    assert report.error == UNVERIFIED and report.answer
    assert len(session.ex.ran) == 1


@pytest.mark.parametrize("changed", [False, True])
def test_compare_the_same_control_across_renumbering_and_respect_real_changes(changed: bool) -> None:
    progress = Progress(Report("es", "Orion"), [], None)
    initial = replace(board(), texts=["Longitud = -2,50 mm", "Área：1,25 %"])
    assert progress.observe(initial)
    progress.applied(parse_line("press #1"), initial)
    after = replace(board(), texts=["Área：1,5 %", "Longitud = -2,50 mm"])
    after.elements[1].selected = changed
    after = replace(after, elements=[replace(after.elements[0], id=33), *after.elements[1:]])

    assert progress.observe(after)
    assert progress.can_run(parse_line("press #33"), after) == changed
    assert bool(progress.report.answer) != changed


def test_no_screen_text_in_a_clarification_or_planner_history() -> None:
    history = []
    progress = Progress(Report("es", "Orion"), history, None)
    initial = replace(board(), texts=["Private value: 10", "Confidential: 20"])
    assert progress.observe(initial)
    progress.applied(parse_line("press #1"), initial)
    after = replace(board(), texts=["Private value: 10", "Confidential: 21"])

    assert progress.observe(after)
    assert not progress.can_run(parse_line("press #1"), after)
    assert progress.report.answer.startswith("¿")
    assert all(word not in str(history) + progress.report.answer for word in ("Private", "Confidential"))


@pytest.mark.parametrize("command,allowed", [
    ("régle la température ambiante", True),
    ("température", False),
    ("área", False),
    ("TEMPERATURE AMBIANTE", True),
])
def test_match_the_full_readout_name_in_the_request(command: str, allowed: bool) -> None:
    progress = Progress(Report("fr", command), [], None)
    before = replace(board(), texts=["Área: 2.50", "Température ambiante: −1,0 °C"])
    assert progress.observe(before)
    progress.applied(parse_line("press #1"), before)
    after = replace(board(), texts=["Área: 2,5", "Température ambiante: 0,0 °C"])

    assert progress.observe(after)
    assert progress.can_run(parse_line("press #1"), after) == allowed


def test_do_not_use_readouts_from_another_window_as_evidence() -> None:
    progress = Progress(Report("en", "Orion"), [], None)
    before = replace(board(), texts=["Offset: 0", "Area: 0"])
    assert progress.observe(before)
    progress.applied(parse_line("press #1"), before)
    after = replace(board(), texts=["Offset: 1", "Area: 0"], window="Other")
    assert progress.observe(after)
    assert progress.can_run(parse_line("press #1"), after)


def test_changing_document_content_is_not_just_a_change_in_metrics() -> None:
    progress = Progress(Report("en", "Orion"), [], None)
    before = replace(board(), texts=["Offset: 0", "Area: 0", "First"])
    assert progress.observe(before)
    progress.applied(parse_line("press #1"), before)
    after = replace(board(), texts=["Offset: 1", "Area: 0", "Second"])
    assert progress.observe(after)
    assert progress.can_run(parse_line("press #1"), after)


@pytest.mark.parametrize("middle", [[], ["wait"]])
def test_unrelated_changes_cannot_finish_a_single_press_with_a_named_target(middle: list[str]) -> None:
    session = ReadoutSession(Planner(["press #1", *middle, "done"]), rounds=5)
    report = session.handle("adjust counter", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert session.ex.ran == ["press #1"]


def test_a_named_readout_can_catch_up_after_the_other_value() -> None:
    progress = Progress(Report("en", "adjust counter"), [], None)
    before = replace(board(), texts=["Counter: 0", "Offset: 0"])
    assert progress.observe(before)
    progress.applied(parse_line("press #1"), before)
    assert progress.observe(replace(board(), texts=["Counter: 0", "Offset: 1"]))
    assert not progress.has_new_effect
    assert progress.expect_delayed_effect()
    assert progress.observe(replace(board(), texts=["Counter: 1", "Offset: 1"]))

    assert progress.has_new_effect and not progress.request_finish()
    assert progress.report.finished and not progress.report.no_effect_steps
