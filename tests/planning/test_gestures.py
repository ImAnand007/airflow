from dataclasses import replace
from time import perf_counter

import pytest
from PIL import Image

from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.pictureencoding import Picture, render_picture
from runtime.progress.messages import CHANGED_ELSEWHERE, NO_EFFECT
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

SIZE = (1280, 720)
FRAME = [75, 120, *SIZE]
TARGET = (860, 460)
SOURCE = (240, 170)
AWAY = (1150, 115)
PRESS = "press #1 860 460"
DRAG = "drag #1 240 170 860 460"


def _snapshot(identifier: int = 1) -> Snapshot:
    canvas = Element(identifier, "AXImage", "canvas", "", handle="canvas", frame=FRAME)
    return Snapshot({"pid": 51}, elements=[canvas], binding=Binding("main"))


def _picture(point: tuple[int, int] | None, side: int = 80, identifier: int = 1,
             color: str = "white", background: str = "black") -> Picture:
    image = Image.new("RGB", SIZE, background)
    if point:
        left, top = point[0] - side // 2, point[1] - side // 2
        image.paste(color, (left, top, left + side, top + side))

    return render_picture(image, FRAME, _snapshot(identifier).elements[0], perf_counter())


def _begin(line: str, background: str = "black") -> Progress:
    progress = Progress(Report("en", "Orion"), [], None)
    snapshot = _snapshot()
    assert progress.observe(snapshot, _picture(None, background=background))
    progress.applied(parse_line(line), snapshot)
    return progress


@pytest.mark.parametrize("line", [PRESS, DRAG, "open #1 860 460", "menu #1 860 460"])
@pytest.mark.parametrize("location", [AWAY, SOURCE])
def test_background_motion_and_drag_origin_alone_cannot_verify_a_destination(
        line: str, location: tuple[int, int]) -> None:
    progress = _begin(line)
    assert progress.observe(_snapshot(), _picture(location))
    assert not progress.has_new_effect
    progress.planning()
    assert not progress.request_finish() and not progress.report.finished


@pytest.mark.parametrize("line", [PRESS, DRAG])
@pytest.mark.parametrize("size", [18, 80])
def test_a_local_change_on_the_renumbered_surface_proves_an_effect(line: str, size: int) -> None:
    progress = _begin(line)
    assert progress.observe(_snapshot(42), _picture(TARGET, size, 42))
    assert progress.has_new_effect
    assert not progress.request_finish() and progress.report.finished


def test_equal_luminance_color_changes_can_be_progress() -> None:
    progress = _begin(DRAG, "#008200")
    assert progress.observe(_snapshot(), _picture(TARGET, 32, color="#ff0000", background="#008200"))
    assert progress.has_new_effect
    assert not progress.request_finish() and progress.report.finished


def test_waiting_cannot_let_a_distant_change_prove_the_result() -> None:
    progress = _begin(PRESS)
    assert progress.observe(_snapshot(), _picture(None))
    assert progress.expect_delayed_effect()
    assert progress.observe(_snapshot(), _picture(AWAY))
    assert not progress.has_new_effect
    assert progress.expect_delayed_effect()
    assert progress.observe(_snapshot(), _picture(TARGET))
    assert progress.has_new_effect and not progress.report.no_effect_steps


@pytest.mark.parametrize("size", [1, 2])
def test_a_single_speck_at_the_destination_is_ignored(size: int) -> None:
    progress = _begin(DRAG)
    assert progress.observe(_snapshot(), _picture(TARGET, size))
    assert not progress.has_new_effect


def test_an_animation_outside_the_click_area_cannot_sustain_a_loop() -> None:
    progress = _begin(PRESS)
    for offset in (0, 120):
        assert progress.observe(_snapshot(), _picture((1100, 100 + offset)))
        progress.applied(parse_line(PRESS), _snapshot())

    assert not progress.observe(_snapshot(), _picture((1100, 340)))
    assert progress.report.error == STUCK


def test_steps_that_change_another_part_of_the_window_are_told_so_and_are_not_a_failure() -> None:
    progress = _begin(PRESS)
    for index, line in enumerate((DRAG, "press #1 400 300", "press #1 500 300")):
        assert progress.observe(_snapshot(), _picture((1100, 100 + 120 * index), 24))
        assert progress.history[-1] == CHANGED_ELSEWHERE and progress.ineffective_run == 0
        progress.applied(parse_line(line), _snapshot())

    assert progress.observe(_snapshot(), _picture((1100, 340), 24))
    assert progress.history[-1] == NO_EFFECT and progress.ineffective_run
    assert not progress.has_new_effect and not progress.report.error


def test_a_blinking_caret_elsewhere_is_nothing_that_changed() -> None:
    progress = _begin(PRESS)

    caret = Image.new("RGB", SIZE, "black")
    caret.paste("white", (AWAY[0] - 1, AWAY[1] - 12, AWAY[0] + 1, AWAY[1] + 12))

    assert progress.observe(_snapshot(), render_picture(caret, FRAME, _snapshot().elements[0], perf_counter()))
    assert progress.history[-1] == NO_EFFECT and progress.ineffective_run == 1


def test_an_opened_dialog_is_still_successful_without_a_fresh_picture() -> None:
    progress = _begin(PRESS)
    assert progress.observe(replace(_snapshot(), dialog="sheet"))
    assert not progress.request_finish() and progress.report.finished


def test_a_replacement_surface_cannot_prove_the_original_drag() -> None:
    progress = _begin(DRAG)
    replacement = _snapshot()
    replacement.elements[0].handle = "other"
    assert progress.observe(replacement, _picture(TARGET))
    assert not progress.has_new_effect


def test_corner_points_are_relative_to_the_surface_not_the_display() -> None:
    progress = _begin("press #1 1280 720")
    assert progress.observe(_snapshot(), _picture(SIZE, 42))
    assert progress.has_new_effect


def test_waiting_on_a_replacement_cannot_adopt_its_gesture_results() -> None:
    progress = _begin(DRAG)
    replacement = _snapshot()
    replacement.elements[0].handle = "replacement"
    assert progress.observe(replacement, _picture(None))
    assert progress.expect_delayed_effect()
    assert progress.observe(replacement, _picture(TARGET))
    assert not progress.has_new_effect


def test_a_clock_change_cannot_prove_a_gesture_even_after_a_wait() -> None:
    progress = _begin(DRAG)
    first = replace(_snapshot(), texts=["Frame 1"])
    assert progress.observe(first, _picture(AWAY))
    assert progress.expect_delayed_effect()
    assert progress.observe(replace(first, texts=["Frame 2"]), _picture(SOURCE))
    assert not progress.has_new_effect


def test_replacing_encoded_content_never_reuses_a_cached_result() -> None:
    progress = _begin(PRESS)
    picture = replace(_picture(TARGET), data_url="data:image/jpeg;base64,AAAA")
    assert not progress.observe(_snapshot(), picture)
    assert progress.report.error and not progress.report.finished
