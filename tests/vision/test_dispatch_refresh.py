from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime.actions import Action
from runtime.desktopstate import NotificationMetadata
from runtime.result import Result
from runtime.screencache import ScreenCache
from runtime.session_policy import log_fields
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, named_window, pixels_for
from tests.vision.test_visual_dispatch import LocalSession


class EditorReader(PictureReader):
    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        info, stats = super().window(pid, limits)
        for node, control in zip(info["tree"]["children"], self.snapshot.elements, strict=True):
            node.update(focused=control.focused, selected=control.selected, value=control.value)
        return info, stats


class Scenario:
    def __init__(self) -> None:
        self.window = named_window()
        self.window.elements[:2] = [
            Element(1, "AXRow", "row", "Draft", handle="row", frame=[10, 80, 150, 60]),
            Element(2, "AXTextArea", "textarea", "Body", handle="editor", frame=[175, 60, 600, 500], focused=True),
        ]
        self.pixels = pixels_for(self.window)
        self.streams = Streams()
        self.ran: list[str] = []
        self.after_press: Callable[[], None] | None = None

    def run(self, lines: str, change: Callable[[], None]) -> Report:
        scenario = self

        class ChangingPlanner(Planner):
            def plan(self, *args: object, picture: str | None = None, **kwargs: object) -> Iterator[Action]:
                if not self.turns:
                    change()
                yield from super().plan(*args, picture=picture, **kwargs)

        class SelectingHands(Hands):
            def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
                result = super().run(action, snap, lang)
                if action.verb == "press" and scenario.after_press:
                    scenario.after_press()
                return result

        hands = SelectingHands(self.pixels)
        self.ran = hands.ran
        reader = EditorReader(self.window)
        cache = ScreenCache(make_observer=self.streams)
        session = LocalSession(ChangingPlanner([lines, "done"]), hands, reader, log=lambda *_: None,
                               watch_factory=lambda: cache, settle_s=0)
        session.picture_request = picture_request(reader, self.pixels, lambda: True)
        return session.handle("edit the document", "en")

    def caret(self) -> None:
        self.pixels.image.paste("black", (400, 160, 403, 192))

    def select(self) -> None:
        row, editor = self.window.elements[:2]
        row.selected = row.focused = True
        editor.focused = False
        self.pixels.image.paste("gray", (20, 160, 320, 280))

    def layout(self) -> None:
        self.streams.latest().emit("AXLayoutChanged", NotificationMetadata(window=self.window.window))


def test_blinking_caret_in_an_unchanged_native_editor_allows_one_write() -> None:
    scenario = Scenario()
    report = scenario.run('type #2 "sample"\ndone', scenario.caret)

    assert report.pictures
    assert scenario.ran == ['type #2 "sample"']


@pytest.mark.parametrize("line", ["press #3", "open #3", "scroll down", 'copy "ingredients"'])
def test_unchanged_destination_survives_a_redundant_layout_notification(line: str) -> None:
    scenario = Scenario()
    report = scenario.run(line + "\ndone", scenario.layout)

    assert report.pictures
    assert scenario.ran == [line]


def test_highlighting_the_row_just_pressed_does_not_block_the_following_key() -> None:
    scenario = Scenario()
    scenario.after_press = scenario.select
    report = scenario.run("press #1\nkey delete\ndone", lambda: None)

    assert report.pictures
    assert scenario.ran == ["press #1", "key delete"]


@pytest.mark.parametrize(("change", "is_strict"), [
    ("value", False), ("identity", False), ("pixels", False), ("focus", True)])
def test_caret_recheck_rejects_an_unverified_destination(
        change: str, is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    scenario = Scenario()

    def alter() -> None:
        scenario.caret()
        editor = scenario.window.elements[1]
        if change == "value":
            editor.value = "replacement"
        if change == "identity":
            editor.handle = "another"
        if change == "focus":
            editor.focused = False
        if change == "pixels":
            scenario.pixels.image.paste("black", (410, 210, 600, 400))

    report = scenario.run('type #2 "sample"', alter)

    assert not scenario.ran
    assert report.stale_dropped == 1


@pytest.mark.parametrize("line", ["press #12 310 390", "drag #12 310 390 310 290"])
def test_stable_whole_window_points_survive_a_redundant_notification(line: str) -> None:
    scenario = Scenario()
    scenario.run(line + "\ndone", scenario.layout)

    assert scenario.ran == [line]


@pytest.mark.parametrize("point", [290, 390])
def test_changed_endpoint_blocks_a_drag_even_after_a_redundant_notification(point: int) -> None:
    scenario = Scenario()

    def change() -> None:
        scenario.layout()
        scenario.pixels.image.paste("black", (610, point * 2, 640, point * 2 + 20))

    report = scenario.run("drag #12 310 390 310 290", change)

    assert not scenario.ran
    assert log_fields(report, False)["actions"][-1]["stale_reason"] == "region"


@pytest.mark.parametrize("change", ["identity", "editor", "selection"])
def test_delete_requires_the_row_that_was_pressed(change: str) -> None:
    scenario = Scenario()

    def change_selection() -> None:
        scenario.select()
        row, editor = scenario.window.elements[:2]
        if change == "identity":
            row.handle = "replacement"
        if change == "editor":
            editor.focused = True
        if change == "selection":
            row.selected = False

    scenario.after_press = change_selection
    report = scenario.run("press #1\nkey delete", lambda: None)

    assert scenario.ran == ["press #1"]
    assert report.stale_dropped == 1
