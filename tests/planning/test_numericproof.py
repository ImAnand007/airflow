from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot


def _view(value: str, tick: int, kind: str = "slider") -> Snapshot:
    role = "AXSlider" if kind == "slider" else "AXIncrementor"
    control = Element(1, role, kind, "Atlas", handle="target", focused=True, value=value)
    other = replace(control, id=2, handle="other", focused=False, value=str(tick))
    return Snapshot({"pid": 9}, elements=[control, other], texts=[f"Frame {tick}"])


@pytest.mark.parametrize("kind", ["slider", "stepper"])
@pytest.mark.parametrize("line", ["key up", "key left", "drag #1 1 2", "drag #1 0 0 4 5"])
def test_progress_requires_a_new_reading_on_the_adjusted_control(kind: str, line: str) -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    before = _view("0.50", 0, kind)
    assert progress.observe(before)
    progress.applied(parse_line(line), before)

    assert progress.observe(_view("0.5", 1, kind))
    assert not progress.has_new_effect
    assert progress.request_finish()
    assert not progress.report.finished

    assert progress.observe(_view("0.6", 2, kind))
    assert not progress.request_finish()
    assert progress.report.finished


@pytest.mark.parametrize("value", ["", "unknown", "NaN", "infinity", "1 dB"])
def test_losing_the_reading_does_not_prove_success(value: str) -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    before = _view("0", 0)
    assert progress.observe(before)
    progress.applied(parse_line("key right"), before)
    assert progress.observe(_view(value, 1))
    assert progress.request_finish()
    assert not progress.report.finished


def test_an_unrelated_control_does_not_block_navigation() -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    before = _view("1", 0)
    before.elements[0].focused = False
    assert progress.observe(before)
    progress.applied(parse_line("key right"), before)
    assert progress.observe(_view("1", 1))
    assert progress.has_new_effect


def test_a_stalled_slider_limits_key_retries_even_with_moving_background_text() -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    for step in range(3):
        before = _view("12", step)
        assert progress.observe(before)
        progress.applied(parse_line("key right"), before)

    assert not progress.observe(_view("12", 3))
    assert progress.report.error == STUCK
