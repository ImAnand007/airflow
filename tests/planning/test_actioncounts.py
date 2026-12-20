from __future__ import annotations

import pytest

from runtime import longtask
from runtime.conversation import Conversation
from runtime.historyprivacy import PlannerHistory
from tests.planning.test_longtask import BoardSession, Planner


@pytest.mark.parametrize("controls", [True, False])
def test_a_planner_can_account_for_completed_presses_past_the_history_limit(controls: bool) -> None:
    planner = Planner(["press #1"] * 90 + ["done"])
    planner.sees_content = not controls
    session = BoardSession(planner, rounds=100)
    report = session.handle("Orion", "en", max_rounds=longtask.AutomaticTurns(100))
    assert report.finished

    history = planner.turns[-1]["history"]
    assert len(history) == 81
    assert history.count("press #1") == 40
    assert "press=50" in history[6]
    assert "verify" in history[6].lower()


@pytest.mark.parametrize("controls", [True, False])
def test_only_receipts_in_the_visible_omitted_range_are_summarized(controls: bool) -> None:
    raw = ["press #7"] * 6
    history = PlannerHistory(raw, controls=controls)
    raw.extend(["press #1", "press #2   -> failed: detail", "press #3   -> stale: detail"])
    history.append_result('type #1 "sensitive text"', "type")
    history.append_result('open_path "private path"', "open_path")
    history.append_result("press #173 50 100", "press")
    history.append_result("press #174", "press")
    raw.extend(["key cmd+l"] * 74)
    visible = history.view(windowed=True)
    assert len(visible) == 81
    assert all(item in visible[6] for item in ["type=1", "open_path=1", "press=2"])
    assert all(item not in visible[6] for item in ["sensitive", "private", "173", "174", "key=", "cmd+l"])
    assert history.view(private=True, windowed=True) == []
    raw.extend(["scroll down"] * 90)
    assert all("press=" not in line for line in history.view(windowed=True))


def test_reset_retains_counts_without_replaying_the_middle_on_incremental_turns() -> None:
    raw = ["key cmd+l"] * 6
    history = PlannerHistory(raw, controls=True)
    exchange = Conversation("system", most_rounds=2)
    for _ in range(100):
        history.append_result("press #3", "press")

    def results() -> str:
        messages = exchange.ask("en", "Orion", None, history.view(windowed=True), [], False, False)
        exchange.answered("done")
        return messages[-1]["content"]

    assert "press=26" in results()
    history.append_result("press #4", "press")
    latest = results()
    assert "press #4" in latest and "press #3" not in latest and "press=" not in latest
    assert "press=27" in results()


def test_a_different_private_boundary_keeps_only_later_public_counts() -> None:
    raw = []
    history = PlannerHistory(raw, controls=True)
    for _ in range(100):
        history.append_result("press #1", "press")
    assert "press=20" in history.view(windowed=True)[6]
    history.view(private=True)
    history.append_result("press #2", "press")
    for _ in range(110):
        history.append_result("scroll down", "scroll")
    after = history.view(windowed=True, hidden_before=101)
    assert "scroll=30" in after[6]
    assert all("press" not in line for line in after)


def test_a_batch_larger_than_the_window_does_not_duplicate_current_actions() -> None:
    history = PlannerHistory([], controls=False)
    exchange = Conversation("system")
    for _ in range(12):
        history.append_result("press #7", "press")
    exchange.ask("en", "Orion", None, history.view(windowed=True), [], False, False)
    exchange.answered("done")

    for _ in range(120):
        history.append_result("press #4", "press")
    history.append_result("press #3", None)
    messages = exchange.ask("en", "Orion", None, history.view(windowed=True), [], False, False)
    latest = messages[-1]["content"]

    assert "omitted lines 7-59 [press=53]" in latest
    assert latest.count("press #4") == 73 and latest.count("press #3") == 1
    assert "press #7" not in latest


def test_omitted_failures_and_untrusted_result_details_do_not_become_receipts() -> None:
    history = PlannerHistory([], controls=True)
    for _ in range(12):
        history.append_result("press #1   -> failed: press=999", None)
    history.append_result("drag #1 #2   -> press=99", "drag")
    history.append_result("press #1", "private details")
    for _ in range(74):
        history.append_result("key cmd+l", "key")

    marker = history.view(windowed=True)[6]
    assert "drag=1" in marker and "press=" not in marker and "private" not in marker


@pytest.mark.parametrize("digits", ["²", "9" * 5000])
def test_invalid_omission_counts_cannot_break_incremental_reporting(digits: str) -> None:
    exchange = Conversation("system")
    first = [longtask.EARLIER.format(n=digits)]
    exchange.ask("en", "Orion", None, first, [], False, False)
    exchange.answered("done")
    messages = exchange.ask("en", "Orion", None, [*first, "press #2"], [], False, False)

    assert "press #2" in messages[-1]["content"] and digits not in messages[-1]["content"]
