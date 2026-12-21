from __future__ import annotations

import pytest

from runtime import loops
from runtime.actions import parse_line
from runtime.progress.tracker import STUCK
from runtime.session_types import Report
from tests.support.longtask_fakes import BoardSession, Planner


def test_a_step_run_three_times_on_a_screen_that_says_the_same_is_a_loop():
    assert loops.is_looping([("press #4", 7)] * 3, "press #4", 7)
    assert loops.is_looping([("press #4", 7), ("key tab", 8), ("press #4", 7), ("key tab", 8), ("press #4", 7)],
                            "press #4", 7)


def test_the_same_step_on_a_screen_that_changed_is_the_task_going_on():
    assert not loops.is_looping([("press #4", 1), ("press #4", 2), ("press #4", 3)], "press #4", 4)
    assert not loops.is_looping([("press #4", 7)] * 3 + [(f"press #{i}", 7) for i in range(10, 20)], "press #4", 7)


def test_a_command_shortcut_run_again_after_its_warning_stops() -> None:
    planner = Planner(["long\nkey cmd+n"] + ["key cmd+n"] * 8)
    session = BoardSession(planner)

    report = session.handle("open a new document", "en")

    assert session.ex.ran == ["key cmd+n"] * 6
    assert report.repeated == "key cmd+n" and report.error == STUCK
    assert any("same command shortcut ran 3 times" in line for line in planner.turns[-1]["history"])


def test_a_shortcut_gets_its_own_warning_in_a_later_sequence() -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")

    assert not loops.is_looping([("key cmd+n", screen) for screen in range(4)], "key cmd+n", 3, line, history)
    assert len(history) == 1

    assert not loops.is_looping([("key cmd+n", screen) for screen in range(10, 13)], "key cmd+n", 12, line, history)
    assert len(history) == 2


@pytest.mark.parametrize(("code", "transcript", "count"), [("en", "open five tabs", 5),
                                                           ("es", "abrí cinco pestañas", 5),
                                                           ("en", "open 4 tabs", 4)])
def test_a_request_that_named_its_repetitions_is_not_ended_before_they_are_done(code: str, transcript: str,
                                                                                 count: int) -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")
    request = Report(lang=code, transcript=transcript)
    ran: list[tuple[str, int]] = []

    for screen in range(count):
        assert not loops.is_looping(ran, "key cmd+n", screen, line, history, request)
        ran.append(("key cmd+n", screen))

    assert history == []
    assert loops.is_looping(ran, "key cmd+n", count, line, history, request)
    assert history == []


def test_a_named_count_does_not_exempt_an_unrelated_shortcut_from_the_loop_guard() -> None:
    history: list[str] = []
    line = parse_line("key cmd+s")
    request = Report(lang="en", transcript="open five tabs")

    assert loops.is_looping([("key cmd+s", 7)] * 3, "key cmd+s", 7, line, history, request)

    ran = [("key cmd+s", screen) for screen in range(3)]
    assert not loops.is_looping(ran, "key cmd+s", 3, line, history, request)
    assert history == [loops.REPEATED.format(line="key cmd+s", n=3)]

    assert not loops.is_looping([("key cmd+s", screen) for screen in range(10, 15)], "key cmd+s", 15,
                                line, history, request)
    assert loops.is_looping([("key cmd+s", screen) for screen in range(6)], "key cmd+s", 5,
                            line, history, request)


def test_a_count_of_one_does_not_cut_off_an_unrelated_shortcut_after_one_run() -> None:
    history: list[str] = []
    line = parse_line("key cmd+s")
    request = Report(lang="en", transcript="open one tab")

    assert not loops.is_looping([("key cmd+s", 0)], "key cmd+s", 1, line, history, request)
    assert history == []


def test_a_completed_named_count_is_not_reused_by_a_later_shortcut_sequence() -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")
    request = Report(lang="en", transcript="open five tabs")
    first = [("key cmd+n", screen) for screen in range(5)] + [("press #1", 9)]
    ran = first + [("key cmd+n", screen) for screen in range(10, 13)]

    assert not loops.is_looping(ran, "key cmd+n", 13, line, history, request)
    assert history == [loops.REPEATED.format(line="key cmd+n", n=3)]

    later = first + [("key cmd+n", screen) for screen in range(10, 16)]
    assert loops.is_looping(later, "key cmd+n", 16, line, history, request)


def test_a_later_sequence_after_a_completed_named_count_gets_the_normal_loop_guard() -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")
    request = Report(lang="en", transcript="open five tabs")
    first = [("key cmd+n", screen) for screen in range(5)] + [("press #1", 9)]

    for screen in range(10, 16):
        ran = first + [("key cmd+n", prior) for prior in range(10, screen)]
        assert not loops.is_looping(ran, "key cmd+n", screen, line, history, request)

    assert history == [loops.REPEATED.format(line="key cmd+n", n=3)]
    later = first + [("key cmd+n", screen) for screen in range(10, 16)]
    assert loops.is_looping(later, "key cmd+n", 16, line, history, request)


def test_a_named_count_without_a_matching_key_does_not_exempt_a_shortcut() -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")
    request = Report(lang="en", transcript="do it five times")
    ran = [("key cmd+n", screen) for screen in range(3)]

    assert not loops.is_looping(ran, "key cmd+n", 3, line, history, request)
    assert history == [loops.REPEATED.format(line="key cmd+n", n=3)]


@pytest.mark.parametrize("transcript", ["open report 2026", "open the 2026 report", "open report 5",
                                        "click tab 5", "open 12:00 tab"])
def test_a_number_in_a_label_is_not_a_requested_repetition(transcript: str) -> None:
    history: list[str] = []
    line = parse_line("key cmd+n")
    request = Report(lang="en", transcript=transcript)
    ran = [("key cmd+n", screen) for screen in range(3)]

    assert not loops.is_looping(ran, "key cmd+n", 3, line, history, request)
    assert history == [loops.REPEATED.format(line="key cmd+n", n=3)]
    assert loops.is_looping([("key cmd+n", screen) for screen in range(6)], "key cmd+n", 5,
                            line, history, request)


def test_a_shortcut_is_recognized_whatever_modifier_comes_first() -> None:
    assert not loops.skips_loop_check("key", "shift+cmd+n")
    assert not loops.skips_loop_check("key", "cmd+shift+n")
    assert loops.skips_loop_check("key", "shift+tab")
    assert loops.skips_loop_check("key", "option+left")
    assert loops.skips_loop_check("scroll", "down")


def test_a_shortcut_spelled_with_another_modifier_order_is_the_same_shortcut() -> None:
    history: list[str] = []

    assert not loops.is_looping([("key shift+cmd+n", screen) for screen in range(4)], "key shift+cmd+n", 3,
                                parse_line("key shift+cmd+n"), history)
    later = [("key cmd+shift+n", screen) for screen in range(7)]
    assert loops.is_looping(later, "key cmd+shift+n", 6, parse_line("key cmd+shift+n"), history)
