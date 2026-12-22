import pytest

from runtime.actions import Action
from runtime.binding import Binding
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
