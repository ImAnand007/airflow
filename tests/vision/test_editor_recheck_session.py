from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.actions import Action
from runtime.result import Result
from runtime.screencache import ScreenCache
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, named_window, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

TYPE = 'type #2 "Heading"'


class EditorReader(PictureReader):
    def __init__(self, snapshot: Snapshot) -> None:
        super().__init__(snapshot)
        self.hook: Callable[[], None] | None = None
        self.hook_skip = 0

    def arm_hook(self, hook: Callable[[], None], skip: int) -> None:
        self.hook, self.hook_skip = hook, skip

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        if self.hook is not None:
            if self.hook_skip > 0:
                self.hook_skip -= 1
            else:
                hook, self.hook = self.hook, None
                hook()
        info, stats = super().window(pid, limits)
        for node, control in zip(info["tree"]["children"], self.snapshot.elements, strict=True):
            node.update(focused=control.focused, selected=control.selected, value=control.value)

        return info, stats


class Scenario:
    def __init__(self, value: str = "Sample body") -> None:
        self.window = named_window()
        self.row = Element(1, "AXRow", "row", "Draft", handle="row", frame=[10, 80, 150, 60])
        self.editor = Element(2, "AXTextArea", "textarea", "Body", handle="editor",
                              frame=[175, 60, 600, 500], focused=True, value=value)
        self.window.elements[:2] = [self.row, self.editor]
        self.pixels = pixels_for(self.window)
        self.streams = Streams()
        self.reader = EditorReader(self.window)
        self.ran: list[str] = []
        self.type_result: Callable[[str], str] = lambda text: text + self.editor.value
        self.paint_after_type = True
        self.hook_after_type = False
        self.hook_skip = 1
        self.hook: Callable[[], None] | None = None

    def run(self, lines: str) -> Report:
        scenario = self

        class EditingHands(Hands):
            def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
                result = super().run(action, snap, lang)
                if action.verb == "type" and action.target == 2:
                    scenario.editor.value = scenario.type_result(action.text or "")
                    if scenario.paint_after_type:
                        scenario.pixels.image.paste("gray", (500, 200, 1100, 800))
                    if scenario.hook_after_type and scenario.hook is not None:
                        scenario.reader.arm_hook(scenario.hook, scenario.hook_skip)
                return result

        hands = EditingHands(self.pixels)
        self.ran = hands.ran
        cache = ScreenCache(make_observer=self.streams)
        session = LocalSession(Planner([lines, "done"]), hands, self.reader, log=lambda *_: None,
                               watch_factory=lambda: cache, settle_s=0)
        session.picture_request = picture_request(self.reader, self.pixels, lambda: True)

        return session.handle("edit the document", "en")


@pytest.mark.parametrize("follow_up", ["key enter", "select all", "focus #2"])
def test_native_editor_follow_up_runs_after_a_verified_edit(follow_up: str) -> None:
    scenario = Scenario()
    report = scenario.run(f"{TYPE}\n{follow_up}\ndone")

    assert report.pictures
    assert report.stale_dropped == 0
    assert report.executed == [TYPE, follow_up]


@pytest.mark.parametrize("follow_up", ["key enter", "select all", "focus #2"])
def test_unverified_native_edit_blocks_editor_follow_ups(follow_up: str) -> None:
    scenario = Scenario()
    scenario.type_result = lambda text: "unrelated"
    report = scenario.run(f"{TYPE}\n{follow_up}")

    assert scenario.ran == [TYPE]
    assert report.stale_dropped == 1


@pytest.mark.parametrize(("follow_up", "hook_skip"), [("select all", 2), ("focus #2", 1)])
def test_follow_up_rejects_a_changed_value_on_the_fresh_read(follow_up: str, hook_skip: int) -> None:
    scenario = Scenario()
    scenario.hook_after_type = True
    scenario.hook_skip = hook_skip
    scenario.hook = lambda: setattr(scenario.editor, "value", "changed")
    report = scenario.run(f"{TYPE}\n{follow_up}")

    assert scenario.ran == [TYPE]
    assert report.stale_dropped == 1


def test_follow_up_rejects_a_pixel_change_during_the_fresh_read() -> None:
    scenario = Scenario()
    scenario.hook_after_type = True
    scenario.hook_skip = 2
    scenario.hook = lambda: scenario.pixels.image.paste("black", (600, 400, 1000, 900))
    report = scenario.run(f"{TYPE}\nselect all")

    assert scenario.ran == [TYPE]
    assert report.stale_dropped == 1


def test_follow_up_rejects_a_structural_change_after_the_verified_edit() -> None:
    scenario = Scenario()
    scenario.hook_after_type = True
    scenario.hook = lambda: scenario.streams.latest().emit("AXFocusedUIElementChanged")
    report = scenario.run(f"{TYPE}\nkey enter")

    assert scenario.ran == [TYPE]
    assert report.stale_dropped == 1


def test_same_field_changed_readback_fails_query_changed_even_with_unchanged_pixels() -> None:
    scenario = Scenario()
    scenario.paint_after_type = False
    scenario.hook_after_type = True
    scenario.hook_skip = 1
    scenario.hook = lambda: setattr(scenario.editor, "value", "Other text")
    report = scenario.run(f"{TYPE}\nkey enter")

    assert scenario.ran == [TYPE]
    assert report.stale_dropped == 1
    assert report.actions[-1]["stale_reason"] == "query_changed"
