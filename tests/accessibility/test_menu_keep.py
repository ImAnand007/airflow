"""The menu bar is read once for the moment between "speech started" and the decision."""
import pytest

from runtime import axtree
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, Executor, Result
from runtime.safety import AllowAll, StopFlag


class QuietExecutor(Executor):
    def _run(self, action, snapshot, language):
        return Result(DONE, action.line())


class Reader:
    def __init__(self):
        self.reads = 0

    def menu_tree(self, pid, limits):
        self.reads += 1
        return {"children": [{"role": "AXMenuBarItem", "title": "File", "children": [{"role": "AXMenuItem", "title": "Save"}]}]}, {"nodes": 3}


def test_a_second_reading_right_after_reuses_the_menus(monkeypatch):
    axtree.forget_menus()
    now = [100.0]
    r = Reader()
    first, _ = axtree._menus(r, 7, "Doc", clock=lambda: now[0])
    now[0] += 1.5
    again, stats = axtree._menus(r, 7, "Doc", clock=lambda: now[0])
    assert r.reads == 1 and again is first and stats.get("kept") is True
    assert [path for path, _ in first] == [("File", "Save")]


def test_they_are_read_again_after_an_action_another_window_or_a_while():
    axtree.forget_menus()
    now = [100.0]
    r = Reader()
    axtree._menus(r, 7, "Doc", clock=lambda: now[0])
    axtree.forget_menus()                                   # Airflow acted
    axtree._menus(r, 7, "Doc", clock=lambda: now[0])
    axtree._menus(r, 7, "Other window", clock=lambda: now[0])
    axtree._menus(r, 8, "Other window", clock=lambda: now[0])
    now[0] += axtree.MENU_KEEP_S + 0.1
    axtree._menus(r, 8, "Other window", clock=lambda: now[0])
    assert r.reads == 5


@pytest.mark.parametrize(("in_web", "reads"), [(True, 1), (False, 2)])
def test_a_step_inside_a_page_leaves_the_menus_of_its_app_as_they_were(in_web, reads):
    axtree.forget_menus()
    reader = Reader()
    button = Element(1, "AXButton", "button", "Next", handle="next", in_web=in_web)
    page = Snapshot(app={"bundle_id": "x", "pid": 7}, window="Doc", elements=[button])
    axtree._menus(reader, 7, "Doc")

    QuietExecutor(reader, AllowAll(), StopFlag()).run(parse_line("press #1"), page, "en")
    axtree._menus(reader, 7, "Doc")

    assert reader.reads == reads


@pytest.mark.parametrize(("point", "page", "reads"), [
    ("300 300", "web", 1), ("20 20", "web", 2), ("300 300", None, 2)])
def test_a_point_of_the_page_in_a_picture_of_the_window_leaves_the_menus_too(
        point: str, page: str | None, reads: int) -> None:
    axtree.forget_menus()
    reader = Reader()
    window = Element(1, "AXImage", "canvas", "the whole window", frame=[0.0, 0.0, 800.0, 600.0], seen=True)
    toolbar = Element(2, "AXButton", "button", "Back", frame=[0.0, 0.0, 60.0, 40.0], handle="back")
    shown = Snapshot(app={"bundle_id": "x", "pid": 7}, window="Doc", elements=[window, toolbar],
                     binding=Binding("window", page=page))
    axtree._menus(reader, 7, "Doc")

    QuietExecutor(reader, AllowAll(), StopFlag()).run(parse_line(f"press #1 {point}"), shown, "en")
    axtree._menus(reader, 7, "Doc")

    assert reader.reads == reads
