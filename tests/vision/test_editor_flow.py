from __future__ import annotations

from collections.abc import Callable

from runtime.actions import Action
from runtime.result import Result
from runtime.screencache import ScreenCache
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import picture_request
from tests.vision.test_dispatch_refresh import EditorReader
from tests.vision.test_look import Hands, Planner, named_window, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

TYPE = 'type #1 "Heading"'
ENTER = "key enter"


class Scenario:
    def __init__(self) -> None:
        self.window = named_window()
        self.editor = Element(1, "AXTextArea", "textarea", "Body", handle="editor",
                              frame=[175, 60, 600, 500], focused=True, value="Sample body")
        self.window.elements = [self.editor]
        self.pixels = pixels_for(self.window)
        self.streams = Streams()
        self.ran: list[str] = []

    def run(self, lines: str, after_type: Callable[[], None]) -> Report:
        scenario = self

        class EditingHands(Hands):
            def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
                result = super().run(action, snap, lang)
                if action.verb == "type":
                    after_type()
                if action.line() == ENTER:
                    scenario.editor.value = "Heading\nSample body"
                return result

        hands = EditingHands(self.pixels)
        self.ran = hands.ran
        reader = EditorReader(self.window)
        cache = ScreenCache(make_observer=self.streams)
        session = LocalSession(Planner([lines, "done"]), hands, reader, log=lambda *_: None,
                               watch_factory=lambda: cache, settle_s=0)
        session.picture_request = picture_request(reader, self.pixels, lambda: True)
        return session.handle("edit the document", "en")

    def insert_heading(self) -> None:
        self.editor.value = "HeadingSample body"
        self.pixels.image.paste("black", (400, 160, 720, 220))

    def insert_other_text(self) -> None:
        self.editor.value = "Other text"
        self.pixels.image.paste("black", (400, 160, 720, 220))


def test_enter_after_exact_heading_insertion_splits_the_editor_line() -> None:
    scenario = Scenario()

    report = scenario.run(f"{TYPE}\n{ENTER}\ndone", scenario.insert_heading)

    assert report.stale_dropped == 0
    assert scenario.ran == [TYPE, ENTER]
    assert scenario.editor.value == "Heading\nSample body"


def test_enter_does_not_follow_a_different_editor_readback() -> None:
    scenario = Scenario()

    report = scenario.run(f"{TYPE}\n{ENTER}\ndone", scenario.insert_other_text)

    assert report.stale_dropped == 1
    assert scenario.ran == [TYPE]
    assert scenario.editor.value == "Other text"
