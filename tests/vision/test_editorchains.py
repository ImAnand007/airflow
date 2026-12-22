from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.desktopstate import NotificationMetadata
from runtime.executor import DONE, STALE, Result
from runtime.screencache import ScreenCache
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import BOARD, PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}
FOCUS, BOLD = "focus #2", "press #1"
SELECT, SELECT_IN = 'select_text "Friday"', 'select_text #2 "Friday"'
Change = Callable[["Page"], None]


class PageReader(PictureReader):
    def __init__(self, page: Page) -> None:
        super().__init__(page.window)
        self.page = page

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        """Expose the live state of the controls."""
        if self.page.is_noisy:
            self.page.streams.latest().emit("AXSelectedTextChanged", NotificationMetadata(window="Editor"))
        info, stats = super().window(pid, limits)
        for node, control in zip(info["tree"]["children"][0]["children"], self.snapshot.elements, strict=True):
            node.update(focused=control.focused, selected=control.selected, value=control.value, enabled=control.enabled)

        return info, stats

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        """The control whose place the point is in."""
        return next((control.handle for control in self.snapshot.elements
                     if control.frame[1] <= y < control.frame[1] + control.frame[3]), None)


class Page:
    def __init__(self, *, focused: bool = False, bold: bool = False, friday_is_bold: bool = False,
                 is_noisy: bool = True) -> None:
        self.bold = Element(1, "AXCheckBox", "checkbox", "Bold", handle="bold", in_web=True, selected=bold,
                            frame=[10.0, 10.0, 60.0, 30.0])
        self.text = Element(2, "AXTextArea", "textarea", "Document", handle="text", in_web=True, focused=focused,
                            frame=[10.0, 60.0, 600.0, 400.0], value="The delivery is on Friday")
        self.window = Snapshot(dict(APP), "Editor", [self.bold, self.text], binding=BOARD)
        self.pixels = pixels_for(self.window)
        self.streams = Streams()
        self.is_noisy, self.friday_is_bold = is_noisy, friday_is_bold
        self.reader = PageReader(self)
        self.while_planned: Change = lambda page: None

    def run(self, *replies: str) -> tuple[Report, list[str], Planner]:
        """What a session does on this page with these replies."""
        hands, planner = PageHands(self), PagePlanner(self, [*replies, "done"])
        session = LocalSession(planner, hands, self.reader, log=lambda *_: None, settle_s=0,
                               watch_factory=lambda: ScreenCache(make_observer=self.streams))
        session.picture_request = picture_request(self.reader, self.pixels, lambda: True)

        return session.handle("put Friday in bold", "en"), hands.ran, planner


class PagePlanner(Planner):
    def __init__(self, page: Page, replies: list[str]) -> None:
        super().__init__(replies)
        self.page = page

    def plan(self, *arguments: object, **options: object) -> Iterator[Action]:
        """Answer after the page did what it does in the meantime."""
        self.page.while_planned(self.page)
        yield from super().plan(*arguments, **options)


class PageHands(Hands):
    def __init__(self, page: Page) -> None:
        super().__init__(page.pixels)
        self.page = page

    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        """Move the keyboard or the selection as the page does, with what the executor answers."""
        super().run(action, snap, lang)
        page, detail = self.page, ""
        target = snap.get(action.target) if action.target is not None else None
        if action.verb == "focus":
            page.text.focused = True
            page.pixels.image.paste("gray", (20, 120, 1220, 920))
        if action.verb in ("select_text", "select"):
            page.text.focused = page.text.focused or (target is not None and target.handle == "text")
            page.bold.selected, detail = page.friday_is_bold, "selected"
            page.pixels.image.paste("lightblue", (400, 300, 600, 340))
        if action.verb == "press":
            page.bold.selected = not page.bold.selected

        return Result(DONE, action.line(), detail)


def set_text(name: str, value: object) -> Change:
    return lambda page: setattr(page.text, name, value)


def open_another_document(page: Page) -> None:
    page.reader.binding = replace(BOARD, url="https://board.example.org/other")


def open_another_app(page: Page) -> None:
    page.window.app = {**APP, "pid": 4}


ELSEWHERE = [open_another_document, open_another_app]


@pytest.mark.parametrize("lines", [[FOCUS], [FOCUS, SELECT], [FOCUS, SELECT_IN], [FOCUS, SELECT, BOLD]])
def test_a_page_that_never_rests_still_takes_a_focus_on_its_text_and_what_follows(lines: list[str]) -> None:
    report, ran, planner = Page().run("\n".join([*lines, "done"]))

    assert ran == lines
    assert report.stale_dropped == 0
    assert len(planner.turns) == 1


@pytest.mark.parametrize("change", [set_text("value", "Somebody else wrote this"), set_text("label", "Comments"),
                                    set_text("handle", "other"), set_text("enabled", False), *ELSEWHERE])
def test_a_focus_is_refused_when_its_text_is_no_longer_what_was_planned(change: Change) -> None:
    page = Page()
    page.while_planned = change
    report, ran, _ = page.run(FOCUS)

    assert ran == []
    assert report.actions[0]["status"] == STALE
