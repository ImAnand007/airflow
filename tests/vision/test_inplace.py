from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action, parse_line
from runtime.binding import Binding
from runtime.desktopstate.guard import record_revision
from runtime.perception.inplace import place_check
from runtime.perception.repaint import Repaint
from runtime.perception.turn import VisualTurn
from runtime.screencache import ScreenCache
from runtime.snapshot import Element, Snapshot
from tests.support.editor import TurnScreen, WatchFactory, view
from tests.support.revisions import Streams

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}
ADDRESS = "https://board.example.org/"
PAGE = Binding("window", (0,), "page", ADDRESS)
NEXT = Element(1, "AXButton", "button", "Next", frame=[10.0, 5.0, 8.0, 8.0], handle="next", in_web=True)
TWIN = Element(2, "AXButton", "button", "Next", frame=[40.0, 5.0, 8.0, 8.0], handle="twin", in_web=True)
FIELD = Element(3, "AXTextField", "textfield", "Name", frame=[10.0, 40.0, 60.0, 8.0], handle="field", in_web=True,
                value="Ana")
ROW = Element(4, "AXRow", "row", "alpha", frame=[10.0, 60.0, 60.0, 8.0], handle="row", selected=True)
PRESS, DOWN = parse_line("press #1"), parse_line("key down")


class LiveApp:
    """An app that answers one question at a time, as it is right now."""

    def __init__(self) -> None:
        self.ax = self
        self.questions = 0
        self.focus: str | None = "page"
        self.on_top: str | None = None
        self.nodes: dict[str, dict[str, object]] = {
            "window": {"AXChildren": ["page"]}, "page": {"AXRole": "AXWebArea", "AXURL": ADDRESS, "AXParent": "window"},
            "sheet": {"AXRole": "AXSheet", "AXParent": "window"}}
        for element in (NEXT, TWIN, FIELD, ROW):
            self.nodes[element.handle] = {
                "AXRole": element.role, "AXTitle": element.label, "AXFrame": element.frame, "AXParent": "page",
                "AXValue": element.value or None, "AXSelected": element.selected, "AXEnabled": True}

    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, handle: str, name: str) -> object:
        self.questions += 1
        if handle == "app":
            return {"AXFocusedWindow": "window", "AXFocusedUIElement": self.focus}.get(name)
        return self.nodes.get(handle, {}).get(name)

    attr = attr_raw

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        self.questions += 1
        node = self.nodes.get(handle)

        return {} if node is None else {name: node.get(name) for name in names}

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        self.questions += 1
        if self.on_top is not None:
            return self.on_top

        return next((handle for handle, node in self.nodes.items() if _holds(node.get("AXFrame"), x, y)), "page")


def _holds(frame: object, x: float, y: float) -> bool:
    return isinstance(frame, list) and frame[0] <= x <= frame[0] + frame[2] and frame[1] <= y <= frame[1] + frame[3]


def page(*elements: Element, **changes: object) -> Snapshot:
    listed = [replace(element) for element in elements or (NEXT, TWIN, FIELD)]

    return Snapshot(**{"app": dict(APP), "window": "Board", "elements": listed, "binding": PAGE, **changes})


@pytest.mark.parametrize("line", ["press #1", "open #1", "press #2", 'type #3 "Eva"', "key down"])
def test_a_control_that_is_as_it_was_read_is_in_place_after_a_handful_of_questions(line: str) -> None:
    app = LiveApp()

    assert place_check(app)(parse_line(line), page())
    assert app.questions <= 20


@pytest.mark.parametrize("now", [
    {"AXFrame": [10.0, 90.0, 8.0, 8.0]}, {"AXTitle": "Delete all"}, {"AXRole": "AXLink"}, {"AXEnabled": False}])
def test_a_control_that_moved_or_was_renamed_or_changed_its_kind_or_went_off_is_not_in_place(now: dict) -> None:
    app = LiveApp()
    app.nodes["next"].update(now)

    assert not place_check(app)(PRESS, page())


def test_a_control_that_was_replaced_is_not_in_place_even_by_one_of_the_same_name() -> None:
    app = LiveApp()
    app.nodes["another"] = app.nodes.pop("next")

    assert not place_check(app)(PRESS, page())


def test_of_two_controls_of_one_name_only_the_one_that_was_read_is_in_place() -> None:
    app = LiveApp()
    app.nodes["next"]["AXFrame"], app.nodes["twin"]["AXFrame"] = TWIN.frame, NEXT.frame

    assert not place_check(app)(PRESS, page())
    assert not place_check(app)(parse_line("press #2"), page())


def test_a_control_under_a_sheet_that_just_came_is_not_in_place() -> None:
    app = LiveApp()
    app.on_top = "sheet"

    assert not place_check(app)(PRESS, page())


def test_a_field_that_holds_another_text_is_not_in_place() -> None:
    app = LiveApp()
    app.nodes["field"]["AXValue"] = "Luis"

    assert not place_check(app)(parse_line('type #3 "Eva"'), page())


def test_a_box_that_was_ticked_meanwhile_is_not_in_place() -> None:
    app, box = LiveApp(), replace(NEXT, role="AXCheckBox", kind="checkbox")
    app.nodes["next"].update({"AXRole": "AXCheckBox", "AXValue": 0})
    assert place_check(app)(PRESS, page(box))

    app.nodes["next"]["AXValue"] = 1

    assert not place_check(app)(PRESS, page(box))


@pytest.mark.parametrize("binding", [None, Binding("other"), Binding("window", (0,), "page", "https://other.example.org/")])
@pytest.mark.parametrize("line", ["press #1", "key down"])
def test_nothing_is_in_place_in_another_window_or_document(binding: Binding | None, line: str) -> None:
    assert not place_check(LiveApp())(parse_line(line), page(binding=binding))


def test_the_keyboard_is_in_place_while_it_is_where_it_was_read_and_holds_the_same() -> None:
    app, focused = LiveApp(), page(NEXT, replace(FIELD, focused=True))
    check = place_check(app)
    app.focus = "field"
    assert check(DOWN, focused) and not check(DOWN, page())

    app.nodes["field"]["AXValue"] = "Luis"
    assert not check(DOWN, focused)

    app.focus = "next"
    assert not check(DOWN, focused)

    app.focus = None
    assert not check(DOWN, page())


@pytest.mark.parametrize("action", [
    Action("key", text="delete"), Action("scroll", text="down"), Action("press", target=9)])
def test_an_erase_and_a_line_that_names_no_control_are_not_judged_by_one_control(action: Action) -> None:
    assert not place_check(LiveApp())(action, page())


def test_a_key_with_rows_selected_and_a_control_with_a_risk_are_left_to_whole_reads() -> None:
    app, buy = LiveApp(), replace(NEXT, label="Buy now")
    app.nodes["next"]["AXTitle"] = "Buy now"

    assert not place_check(app)(DOWN, page(ROW))
    assert not place_check(app)(PRESS, page(buy))


class RestlessPage:
    """A page that says something changed in it while every read of it is taken."""

    def __init__(self, is_quiet_at_first: bool = False) -> None:
        self.app, self.streams = LiveApp(), Streams()
        self.after_first_read: dict[str, object] = {}     # what the page does to the control right after that read
        self.first_read: dict[str, object] = {}           # what only that read has, as when the app was busy
        self.cache = ScreenCache(make_observer=self.streams)
        self.reads = 0
        self.turn = VisualTurn(lambda: False, WatchFactory(), self.cache, Repaint(is_in_place=place_check(self.app)))
        self.planned = self.read(is_stale=not is_quiet_at_first)
        self.turn.arm(self.planned, self.cache)
        self.turn.begin(TurnScreen(), self.planned, view())
        self.reads = 0

    def say_it_changed(self) -> None:
        """Make the first rule take a read of its own before the line is judged on a newer one."""
        self.streams.latest().emit("AXValueChanged")

    def read(self, is_stale: bool = True) -> Snapshot:
        self.reads += 1
        node = self.app.nodes["next"]
        control = replace(NEXT, label=str(node["AXTitle"]), frame=node["AXFrame"], enabled=bool(node["AXEnabled"]))
        snapshot = page(control, TWIN, FIELD)
        if self.reads == 1:
            snapshot = replace(snapshot, **self.first_read)
        changes_after_it = self.reads == 1 and bool(self.after_first_read)
        record_revision(snapshot, self.cache.watch(APP["pid"]), is_stale=is_stale and not changes_after_it)
        if changes_after_it:
            node.update(self.after_first_read)
            self.streams.latest().emit("AXValueChanged")

        return snapshot

    def run(self, action: Action) -> Snapshot | None:
        return self.turn.confirmed(action, self.planned, None, self.read)


@pytest.mark.parametrize("action", [PRESS, DOWN])
def test_a_line_runs_after_one_read_of_a_page_that_never_rests(action: Action) -> None:
    restless = RestlessPage()

    assert restless.run(action) is not None
    assert restless.reads == 1


def test_a_control_covered_after_the_read_takes_a_second_whole_read() -> None:
    restless = RestlessPage()
    restless.app.on_top = "sheet"

    restless.run(PRESS)

    assert restless.reads == 2


def test_a_control_with_another_name_is_refused_on_the_read_itself() -> None:
    restless = RestlessPage()
    restless.app.nodes["next"]["AXTitle"] = "Delete all"

    assert restless.run(PRESS) is None


@pytest.mark.parametrize(("on_top", "reads"), [(None, 1), ("sheet", 2)])
def test_the_read_that_the_first_rule_took_is_not_taken_again(on_top: str | None, reads: int) -> None:
    restless = RestlessPage(is_quiet_at_first=True)
    restless.app.on_top = on_top
    restless.say_it_changed()

    assert restless.run(PRESS) is not None
    assert restless.reads == reads


@pytest.mark.parametrize("now", [{"AXTitle": "Delete all"}, {"AXEnabled": False}, {"AXFrame": [10.0, 90.0, 8.0, 8.0]}])
def test_a_control_that_the_page_changes_after_the_first_read_is_not_pressed_on_that_read(now: dict) -> None:
    restless = RestlessPage(is_quiet_at_first=True)
    restless.after_first_read = now
    restless.say_it_changed()

    checked = restless.run(PRESS)

    assert restless.reads > 1
    assert checked is None or checked.get(1).frame == restless.app.nodes["next"]["AXFrame"]


@pytest.mark.parametrize("passing", [
    {"stats": {"window": {"error": "cannot complete"}}},
    {"elements": [replace(NEXT, enabled=False), replace(TWIN), replace(FIELD)]}])
def test_a_first_read_that_a_busy_app_answered_badly_does_not_refuse_the_line(passing: dict) -> None:
    restless = RestlessPage(is_quiet_at_first=True)
    restless.first_read = passing
    restless.say_it_changed()

    assert restless.run(PRESS) is not None


def test_a_line_after_another_of_its_reply_takes_two_whole_reads() -> None:
    restless = RestlessPage()
    restless.turn.after_step(parse_line("press #2"), restless.planned, restless.planned)

    assert restless.run(PRESS) is not None
    assert restless.reads == 2


def test_the_strict_gates_take_two_whole_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    restless = RestlessPage()

    assert restless.run(PRESS) is not None
    assert restless.reads == 2
