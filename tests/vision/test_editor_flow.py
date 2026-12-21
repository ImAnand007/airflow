from __future__ import annotations

from collections.abc import Callable

from runtime.actions import Action
from runtime.result import Result
from runtime.screencache import ScreenCache
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, named_window, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

TYPE = 'type #1 "Heading"'
ENTER = "key enter"
NEWLINE = "\n"


class EditorReader(PictureReader):
    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        """Expose the editor's live focus, selection and readback value."""
        info, stats = super().window(pid, limits)
        for node, control in zip(info["tree"]["children"], self.snapshot.elements, strict=True):
            node.update(focused=control.focused, selected=control.selected, value=control.value)

        return info, stats


class Scenario:
    def __init__(self) -> None:
        self.window = named_window()
        self.editor = Element(1, "AXTextArea", "textarea", "Body", handle="editor",
                              frame=[175, 60, 600, 500], focused=True, value="Sample body")
        self.window.elements = [self.editor]
        self.caret = 0
        self.pixels = pixels_for(self.window)
        self.streams = Streams()
        self.ran: list[str] = []

    def run(self, lines: str, after_type: Callable[[], None]) -> Report:
        """Run one edit-and-enter plan against the synthetic editor."""
        scenario = self

        class EditingHands(Hands):
            def run(self, action: Action, snapshot: Snapshot, lang: str) -> Result:
                """Apply the edit at the tracked caret before recording the action."""
                result = super().run(action, snapshot, lang)
                if action.verb == "type" and action.text is not None:
                    scenario.insert(action.text)
                    after_type()
                if action.line() == ENTER:
                    scenario.insert(NEWLINE)

                return result

        hands = EditingHands(self.pixels)
        self.ran = hands.ran
        reader = EditorReader(self.window)
        cache = ScreenCache(make_observer=self.streams)
        session = LocalSession(Planner([lines, "done"]), hands, reader, log=lambda *_: None,
                               watch_factory=lambda: cache, settle_s=0)
        session.picture_request = picture_request(reader, self.pixels, lambda: True)
        return session.handle("edit the document", "en")

    def insert(self, text: str) -> None:
        """Insert text at the tracked caret and leave the caret after it."""
        body = self.editor.value
        self.editor.value = body[:self.caret] + text + body[self.caret:]
        self.caret += len(text)

    def paint_editor(self) -> None:
        """Show the typed line in the editor's pixels."""
        self.pixels.image.paste("black", (400, 160, 720, 220))

    def change_readback(self) -> None:
        """Report different editor text without changing the pixels."""
        self.editor.value = "Other text"


def test_enter_after_exact_heading_insertion_splits_the_editor_line() -> None:
    scenario = Scenario()

    report = scenario.run(f"{TYPE}\n{ENTER}\ndone", scenario.paint_editor)

    assert report.stale_dropped == 0
    assert scenario.ran == [TYPE, ENTER]
    assert scenario.editor.value == "Heading\nSample body"
    assert scenario.caret == len("Heading\n")


def test_enter_does_not_follow_a_different_editor_readback() -> None:
    scenario = Scenario()

    report = scenario.run(f"{TYPE}\n{ENTER}\ndone", scenario.change_readback)

    rejected = [action for action in report.actions if action["line"] == ENTER]

    assert report.stale_dropped == 1
    assert scenario.ran == [TYPE]
    assert scenario.editor.value == "Other text"
    assert [action["stale_reason"] for action in rejected] == ["query_changed"]
