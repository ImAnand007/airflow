from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.longtask import MAX_REPEATS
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

    assert not report.error and report.repeated == ""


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
