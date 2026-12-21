from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.longtask import MAX_REPEATS
from runtime.progress.stagnation import is_requested_repeat
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot


def _clock(step: int) -> str:
    return f"12:00:{step % 60:02d}"


def _snapshot(step: int, page: str = "A", *, clock: int = 0, counter: int | None = None) -> Snapshot:
    elements = [
        Element(2 * step + index, "AXButton", "button", f"Control {index}", frame=[index * 40, 0, 30, 30],
                handle=[index])
        for index in (1, 2)
    ]
    texts = [f"Page {page}", f"Clock {_clock(clock)}"]
    if counter is not None:
        texts.append(f"Counter: {counter}")

    return Snapshot({"pid": 9}, elements=elements, texts=texts)


@pytest.mark.parametrize("line", ["press #1", "key cmd+r", "key right"])
def test_clock_noise_does_not_hide_a_repeated_no_effect_action(line: str) -> None:
    report = Report(lang="en", transcript="Try")
    history: list[str] = []
    progress = Progress(report, history, None)
    action = parse_line(line)
    assert progress.observe(_snapshot(0, clock=0))

    for step in range(1, MAX_REPEATS + 1):
        snapshot = _snapshot(step, clock=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        observed = progress.observe(snapshot)

    assert not observed
    assert report.error == STUCK and report.repeated == line
    assert report.no_effect_steps == MAX_REPEATS
    assert _clock(1) not in str(history)


def test_clock_noise_and_renumbered_ids_do_not_hide_a_short_cycle() -> None:
    report = Report(lang="en", transcript="Try")
    progress = Progress(report, [], None)
    assert progress.observe(_snapshot(0, "A", clock=0))

    for step in range(1, MAX_REPEATS * 2 + 1):
        snapshot = _snapshot(step, "B" if step % 2 else "A", clock=step)
        target = 2 * step + (1 if step % 2 else 2)
        action = parse_line(f"press #{target}")
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        observed = progress.observe(snapshot)

    assert not observed
    assert report.error == STUCK and report.repeated == action.line()


def test_an_advancing_counter_is_not_stagnation_despite_clock_noise() -> None:
    report = Report(lang="en", transcript="Try")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    assert progress.observe(_snapshot(0, counter=0))

    for step in range(1, 7):
        snapshot = _snapshot(step, clock=step, counter=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        assert progress.observe(snapshot)

    assert not report.error


def test_requested_repetitions_are_not_stagnation_despite_clock_noise() -> None:
    report = Report(lang="en", transcript="open five tabs")
    history: list[str] = []
    progress = Progress(report, history, None)
    action = parse_line("key cmd+n")
    assert progress.observe(_snapshot(0, clock=0))

    for step in range(1, 6):
        snapshot = _snapshot(step, clock=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        assert progress.observe(snapshot)
        assert not any("cycle" in entry for entry in history)

    assert not report.error and report.repeated == ""
    assert not progress.can_run(action, _snapshot(6, clock=6))
    assert report.error == STUCK and report.repeated == "key cmd+n"


def test_a_named_count_does_not_exempt_an_unrelated_key_from_stagnation() -> None:
    report = Report(lang="en", transcript="open five tabs")
    progress = Progress(report, [], None)
    action = parse_line("key cmd+s")
    assert progress.observe(_snapshot(0, clock=0))

    for step in range(1, MAX_REPEATS + 1):
        snapshot = _snapshot(step, clock=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        observed = progress.observe(snapshot)

    assert not observed and report.error == STUCK and report.repeated == "key cmd+s"


def test_a_completed_named_count_does_not_exempt_a_later_key_sequence() -> None:
    action = parse_line("key cmd+n")
    report = Report(lang="en", transcript="open five tabs")
    attempts = [(7, screen) for screen in range(5)] + [(8, 9)] + [(7, screen) for screen in range(10, 13)]

    assert not is_requested_repeat(attempts, action, report)


def test_a_named_count_does_not_exempt_an_unrelated_key_from_cycles() -> None:
    action = parse_line("key cmd+s")
    report = Report(lang="en", transcript="open five tabs")
    attempts = [(7, screen) for screen in range(3)]

    assert not is_requested_repeat(attempts, action, report)


@pytest.mark.parametrize(("before_time", "after_time"), [("0:01:23", "0:01:24"),
                                                         ("1:02:03", "1:02:04"),
                                                         ("9:05:03", "9:05:04"),
                                                         ("00:01:23", "00:01:24")])
def test_media_timestamp_changes_are_still_an_effect(before_time: str, after_time: str) -> None:
    report = Report(lang="en", transcript="Play the video")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    before = replace(_snapshot(0), texts=[f"Player {before_time}"])
    after = replace(_snapshot(0), texts=[f"Player {after_time}"])
    assert progress.observe(before)

    progress.applied(action, before)
    assert progress.observe(after)
    assert progress.has_new_effect and report.no_effect_steps == 0


@pytest.mark.parametrize(("before_time", "after_time"), [("9:05:03 AM", "9:05:04 AM"),
                                                         ("9:05:03 p.m.", "9:05:04 p.m."),
                                                         ("9:05 AM", "9:06 AM")])
def test_single_digit_hour_wall_clock_ticks_are_not_an_effect(before_time: str, after_time: str) -> None:
    report = Report(lang="en", transcript="Try")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    before = replace(_snapshot(0), texts=[f"Clock {before_time}"])
    after = replace(_snapshot(0), texts=[f"Clock {after_time}"])
    assert progress.observe(before)

    progress.applied(action, before)
    progress.observe(after)
    assert not progress.has_new_effect and report.no_effect_steps == 1


def test_a_named_count_does_not_exempt_a_pressed_button_from_stagnation() -> None:
    report = Report(lang="en", transcript="open five tabs")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    assert progress.observe(_snapshot(0, clock=0))

    for step in range(1, MAX_REPEATS + 1):
        snapshot = _snapshot(step, clock=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        observed = progress.observe(snapshot)

    assert not observed and report.error == STUCK and report.repeated == "press #1"


@pytest.mark.parametrize("transcript", ["open report 2026", "open the 2026 report"])
@pytest.mark.parametrize("line", ["press #1", "key cmd+n", "drag #1 10 10 20 20"])
def test_a_number_in_the_request_does_not_disarm_the_loop_guard(line: str, transcript: str) -> None:
    report = Report(lang="en", transcript=transcript)
    progress = Progress(report, [], None)
    action = parse_line(line)
    assert progress.observe(_snapshot(0, clock=0))

    for step in range(1, MAX_REPEATS + 1):
        snapshot = _snapshot(step, clock=step)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        observed = progress.observe(snapshot)

    assert not observed and report.error == STUCK and report.repeated == line


def test_a_changed_schedule_time_in_text_is_still_an_effect() -> None:
    report = Report(lang="en", transcript="Update the schedule")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    before = replace(_snapshot(0), texts=["Standup 12:00"])
    after = replace(_snapshot(0), texts=["Standup 13:00"])
    assert progress.observe(before)

    progress.applied(action, before)
    assert progress.observe(after)
    assert progress.has_new_effect and report.no_effect_steps == 0


def test_a_changed_schedule_time_in_a_label_is_still_an_effect() -> None:
    report = Report(lang="en", transcript="Update the schedule")
    progress = Progress(report, [], None)
    action = parse_line("press #1")
    row = Element(1, "AXRow", "row", "Standup 12:00", handle="row")
    before = Snapshot({"pid": 9}, elements=[row], texts=["Schedule"])
    after = Snapshot({"pid": 9}, elements=[replace(row, label="Standup 13:00")], texts=["Schedule"])
    assert progress.observe(before)

    progress.applied(action, before)
    assert progress.observe(after)
    assert progress.has_new_effect and report.no_effect_steps == 0


def test_pagination_is_not_stagnation_despite_clock_noise() -> None:
    report = Report(lang="en", transcript="Try")
    progress = Progress(report, [], None)
    action = parse_line("scroll down")
    assert progress.observe(_snapshot(0, "1"))

    for page in range(2, 8):
        snapshot = _snapshot(page, str(page), clock=page)
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        assert progress.observe(snapshot)

    assert not report.error


def test_an_edit_with_clock_like_text_is_still_an_effect() -> None:
    report = Report(lang="en", transcript="Update the field")
    progress = Progress(report, [], None)
    field = Element(1, "AXTextField", "textfield", "Time", handle="field")
    before = Snapshot({"pid": 9}, elements=[field], texts=[f"Clock {_clock(0)}"])
    after = Snapshot({"pid": 9}, elements=[replace(field, value="12:00:01")], texts=[f"Clock {_clock(1)}"])
    assert progress.observe(before)

    progress.applied(parse_line("type #1 \"12:00:01\""), before)
    assert progress.observe(after)

    assert progress.has_new_effect
