from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import axtree
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import Result
from runtime.historyprivacy import safe_controls_line
from tests.support.progress_fakes import Replay

SEND = "press #1"
SENT = "Sent: 4 people, Friday at 8:30 PM."
FORM = Binding("window", page="form", url="https://example.org/book")


class Form(Replay):
    """A form whose page tells that it was sent below what the window shows."""

    def __init__(self, replies: list[str], sent: Binding = FORM, says: str = SENT) -> None:
        super().__init__([["Book a table"]], replies)
        self.sent, self.says = sent, says
        self.run_line, self.ex.run = self.ex.run, self.run
        self.times = 0

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.times += action.line() == SEND

        return self.run_line(action, snapshot, language)

    def _read_front(self, heard: object) -> Snapshot:
        below = ("Cancel up to a day before.", *([self.says] if self.times else []))

        return Snapshot(app={"bundle_id": "test", "pid": 1}, binding=self.sent if self.times else FORM,
                        elements=[Element(1, "AXButton", "button", "Send", handle="send", in_web=True)],
                        texts=["Book a table"], texts_out_of_view=below)


def entries(form: Form) -> list[str]:
    return [line for line in form.brain.histories[1] if line.startswith(SEND)]


def test_what_a_step_wrote_out_of_view_is_told_with_it() -> None:
    form = Form([f"{SEND}\nwait", "done"])

    report = form.handle("send the form", "en")

    assert entries(form)[0].endswith(f"elsewhere on this page, out of view: {SENT}")
    assert "Cancel" not in entries(form)[0]
    assert SENT in report.actions[0]["effect"]


def test_a_page_that_only_a_clock_changes_out_of_view_tells_nothing() -> None:
    form = Form([f"{SEND}\nwait", "done"], says="10:42:07")

    form.handle("send the form", "en")

    assert "out of view" not in entries(form)[0]


def test_what_another_page_has_below_is_no_news_of_the_step() -> None:
    form = Form([f"{SEND}\nwait", "done"], sent=replace(FORM, url="https://example.org/thanks"))

    form.handle("send the form", "en")

    assert "out of view" not in entries(form)[0]


def test_a_planner_that_sees_only_controls_is_not_told_the_words() -> None:
    form = Form([f"{SEND}\nwait", "done"])
    form.handle("send the form", "en")

    assert "4 people" not in (safe_controls_line(entries(form)[0]) or "")


class Basket(Form):
    """A page where the button of a thing goes away with it, and the next one takes its number."""

    def _read_front(self, heard: object) -> Snapshot:
        names = ["Remove whisk", "Remove green mug"][self.times:]
        elements = [Element(number, "AXButton", "button", name, handle=name, in_web=True)
                    for number, name in enumerate(names, start=1)]

        return Snapshot(app={"bundle_id": "test", "pid": 1}, binding=FORM, elements=elements, texts=names)


def test_a_control_that_went_away_with_its_press_is_told_as_gone() -> None:
    basket = Basket([f"{SEND}\nwait", "done"])

    basket.handle("take out the whisk", "en")

    assert basket.times == 1 and entries(basket)[0].count("it is not on the page any more") == 1


def test_a_control_that_stays_is_not_told_as_gone() -> None:
    form = Form([f"{SEND}\nwait", "done"])

    form.handle("send the form", "en")

    assert "any more" not in entries(form)[0]


def text(words: str, **more: object) -> dict:
    return {"role": "AXStaticText", "value": words, "in_web": True, **more}


def test_a_read_keeps_the_text_out_of_view_apart_from_what_is_shown() -> None:
    tree = {"role": "AXWindow", "children": [{"role": "AXWebArea", "in_web": True, "children": [
        text("Book a table"), text(SENT, offscreen=True)]}]}

    read = axtree._window_read(tree, 150)

    assert read.static.labels == ["Book a table"] and list(read.static.out_of_view) == [SENT]


@pytest.mark.parametrize("secret", [{"secure": True}, {"subrole": "AXSecureTextField"}])
def test_a_protected_text_out_of_view_is_not_kept(secret: dict) -> None:
    tree = {"role": "AXWindow", "children": [{"role": "AXWebArea", "in_web": True, "children": [
        text("hunter2", offscreen=True, **secret)]}]}

    assert not axtree._window_read(tree, 150).static.out_of_view
