from base64 import b64encode
from io import BytesIO

import pytest
from PIL import Image

from runtime.actions import Action
from runtime.binding import Binding
from runtime.look import Picture
from runtime.progress.cycles import CYCLE
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot


def _window(handle: object, title: str = "") -> Snapshot:
    return Snapshot({"pid": 1}, window=title, binding=Binding(handle))


@pytest.mark.parametrize("screens", [
    [_window(handle) for handle in range(8)],
    [_window([handle]) for handle in range(8)],
    [_window(1, f"{letter}.txt") for letter in "abcdefgh"],
])
def test_each_distinct_window_or_document_can_extend_a_task(screens: list[Snapshot]) -> None:
    progress = Progress(Report("en", ""), [], None)
    assert progress.observe(screens[0])
    action = Action("press", target=1)

    for snapshot in screens[1:]:
        assert progress.can_run(action)
        progress.applied(action)
        assert progress.observe(snapshot)
        assert progress.has_new_effect


def test_returning_to_the_same_two_windows_is_a_cycle() -> None:
    progress = Progress(Report("en", ""), [], None)
    assert progress.observe(_window([0]))
    action = Action("press", target=1)

    for handle in [1, 0, 1, 0, 1]:
        progress.applied(action)
        assert progress.observe(_window([handle]))

    progress.applied(action)
    assert not progress.observe(_window([0]))
    assert progress.report.error == STUCK


def test_a_title_that_counts_is_not_a_new_effect() -> None:
    def page(tab: str, count: int) -> Snapshot:
        title = f"Settings {count}"
        elements = [Element(1, "AXRadioButton", "radio", tab, selected=True),
                    Element(2, "AXMenuItem", "menu", f"Window > {title}", region="menubar")]
        return Snapshot({"pid": 1}, window=title, elements=elements)

    progress = Progress(Report("en", ""), [], None)
    assert progress.observe(page("Mail", 0))
    turns = [(name, count) for count, name in enumerate(["Privacy", "Mail"] * 4, start=1)]

    still_going = []
    for name, count in turns:
        progress.applied(Action("press", target=1))
        still_going.append(progress.observe(page(name, count)))

    assert not all(still_going)
    assert progress.report.error == STUCK


def test_a_round_trip_is_noticed_when_each_picture_comes_after_the_read() -> None:
    def tab(name: str) -> Snapshot:
        return Snapshot({"pid": 1}, elements=[Element(1, "AXRadioButton", "radio", name, selected=True)])

    pictures = {"Mail": _picture_of(40), "Privacy": _picture_of(200)}
    history: list[str] = []
    progress = Progress(Report("en", ""), history, None)
    assert progress.observe(tab("Mail"), pictures["Mail"])

    for name in ["Privacy", "Mail"] * 2:
        progress.applied(Action("press", target=1))
        assert progress.observe(tab(name))
        assert progress.observe(tab(name), pictures[name])

    assert history[-1] == CYCLE.format(width=2, count=2)


def test_opening_and_leaving_a_panel_built_anew_each_time_is_a_cycle() -> None:
    def view(name: str, build: int) -> Snapshot:
        control = Element(1, "AXButton", "button", name, frame=[10.0, 20.0, 80.0, 30.0], handle=[name, build])
        return Snapshot({"pid": 1}, elements=[control])

    history: list[str] = []
    progress = Progress(Report("en", ""), history, None)
    here = view("Edit", 0)
    assert progress.observe(here)

    for build, name in enumerate(["Cancel", "Edit"] * 2):
        progress.applied(Action("press", target=1), here)
        here = view(name, build)
        assert progress.observe(here)

    assert history[-1] == CYCLE.format(width=2, count=2)


def test_controls_of_one_name_at_two_places_are_not_one_step_repeated() -> None:
    page = Snapshot({"pid": 1}, elements=[
        Element(number, "AXButton", "button", "Edit", frame=[10.0, 40.0 * number, 80.0, 30.0], handle=[number])
        for number in range(1, 7)])
    history: list[str] = []
    progress = Progress(Report("en", ""), history, None)
    assert progress.observe(page)

    for element in page.elements:
        progress.applied(Action("press", target=element.id), page)
        assert progress.observe(page)

    assert not any("in a cycle" in line for line in history)


def _picture_of(shade: int) -> Picture:
    image, buffer = Image.new("RGB", (400, 300), (shade, shade, shade)), BytesIO()
    image.save(buffer, format="PNG")

    return Picture("data:image/png;base64," + b64encode(buffer.getvalue()).decode("ascii"), 1, 400, 300, 1.0)
