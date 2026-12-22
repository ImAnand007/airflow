from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.chain import HAS_KEYBOARD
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
        self.after: Change = lambda page: None

    def insert(self, *controls: Element) -> None:
        """Put new controls before the ones of this page, which moves the numbers of the rest."""
        self.window.elements[:0] = controls
        for number, control in enumerate(self.window.elements, 1):
            control.id = number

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
        if action.verb in ("select_text", "press"):
            page.after(page)

        return Result(DONE, action.line(), detail)


def give_keyboard_to_another_field(page: Page) -> None:
    page.text.focused = False
    page.insert(Element(3, "AXTextField", "textfield", "Search", handle="search", in_web=True, focused=True,
                        frame=[400.0, 10.0, 200.0, 30.0]))


def set_text(name: str, value: object) -> Change:
    return lambda page: setattr(page.text, name, value)


def set_bold(name: str, value: object) -> Change:
    return lambda page: setattr(page.bold, name, value)


def open_another_document(page: Page) -> None:
    page.reader.binding = replace(BOARD, url="https://board.example.org/other")


def open_another_app(page: Page) -> None:
    page.window.app = {**APP, "pid": 4}


ELSEWHERE = [open_another_document, open_another_app]


@pytest.mark.parametrize("lines", [[FOCUS], [FOCUS, SELECT], [FOCUS, SELECT_IN], [FOCUS, "select all"],
                                   [FOCUS, SELECT, BOLD]])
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


@pytest.mark.parametrize("is_noisy", [True, False])
@pytest.mark.parametrize(("was_on", "is_on"), [(True, False), (False, False), (True, True)])
@pytest.mark.parametrize("lines", [[SELECT, BOLD], [SELECT_IN, BOLD], ["select all", BOLD]])
def test_a_format_button_is_pressed_after_words_are_selected(
        lines: list[str], was_on: bool, is_on: bool, is_noisy: bool) -> None:
    page = Page(focused=True, bold=was_on, friday_is_bold=is_on, is_noisy=is_noisy)
    report, ran, _ = page.run("\n".join([*lines, "done"]))

    assert ran == lines
    assert report.stale_dropped == 0


def test_a_format_that_the_selected_words_already_have_is_not_taken_away() -> None:
    report, ran, _ = Page(focused=True, friday_is_bold=True).run(f"{SELECT}\n{BOLD}")

    assert ran == [SELECT]
    assert report.actions[-1]["status"] == STALE


@pytest.mark.parametrize("change", [set_bold("label", "Italic"), set_bold("label", "Delete"), set_bold("handle", "other"),
                                    set_bold("enabled", False), *ELSEWHERE])
def test_a_button_after_selected_words_is_refused_when_it_is_not_the_planned_one(change: Change) -> None:
    page = Page(focused=True, bold=True)
    page.after = change
    report, ran, _ = page.run(f"{SELECT}\n{BOLD}")

    assert ran == [SELECT]
    assert report.actions[-1]["status"] == STALE


def test_with_the_strict_gates_a_button_that_is_a_risk_is_refused_after_words_are_selected(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.strictness.is_strict", lambda: True)
    page = Page(focused=True, bold=True)
    page.bold.label = "Delete"
    report, ran, _ = page.run(f"{SELECT}\n{BOLD}")

    assert ran == [SELECT]
    assert report.actions[-1]["status"] == STALE


@pytest.mark.parametrize("line", ["key cmd+b", 'type "Monday"', "copy"])
def test_a_line_for_the_keyboard_runs_on_the_words_that_were_selected(line: str) -> None:
    report, ran, _ = Page().run(f"{SELECT_IN}\n{line}\ndone")

    assert ran == [SELECT_IN, line]
    assert report.stale_dropped == 0


@pytest.mark.parametrize("line", ["key cmd+b", 'type "Monday"', "copy"])
@pytest.mark.parametrize("change", [give_keyboard_to_another_field, set_text("value", "Somebody else wrote this"),
                                    *ELSEWHERE])
def test_a_line_for_the_keyboard_is_refused_when_the_selected_words_lost_it(change: Change, line: str) -> None:
    page = Page()
    page.after = change
    report, ran, _ = page.run(f"{SELECT_IN}\n{line}")

    assert ran == [SELECT_IN]
    assert report.actions[-1]["status"] == STALE


def test_the_selected_words_are_known_by_the_number_their_text_has_now() -> None:
    page = Page()
    page.while_planned = lambda changed: changed.insert(
        Element(3, "AXButton", "button", "Undo", handle="undo", in_web=True, frame=[400.0, 10.0, 60.0, 30.0]))
    report, ran, _ = page.run(f"{SELECT_IN}\ncopy\ndone")

    assert ran == ['select_text #3 "Friday"', "copy"]
    assert report.stale_dropped == 0


def test_a_focus_on_the_text_that_has_the_keyboard_is_answered_without_running_it() -> None:
    report, ran, planner = Page(focused=True).run(f"{FOCUS}\n{SELECT}")

    assert ran == [SELECT]
    assert report.executed == [FOCUS, SELECT]
    assert any(HAS_KEYBOARD in line for line in planner.turns[1]["history"])


def test_a_focus_runs_when_another_control_also_has_the_keyboard() -> None:
    page = Page(focused=True)
    page.bold.focused = True
    _, ran, _ = page.run(FOCUS)

    assert ran == [FOCUS]
