"""A line the router itself chose for a request is not vetoed by the review of that same request.

No Mac: the review reads a fake screen and a fake brain, and the snapshot carries a binding the
reader no longer matches, which is exactly the state a page that is still loading produces.
"""
from __future__ import annotations

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.fast import BRAIN, READY, Router, Step
from runtime.intent_review import IntentReview
from runtime.snapshot import Element, Snapshot

FIRST = 'open_url "https://search.example/?q=thing"'
SECOND = 'open_url "https://example.com"'
REQUEST = "search the news and open example"


class Accessibility:
    def app_element(self, pid: int) -> object:
        return "app"

    def attr_raw(self, handle: object, name: str) -> object:
        return "another window"

    def attr(self, handle: object, name: str) -> object:
        return "another window"


class Reader:
    ax = Accessibility()

    def front(self) -> dict:
        return {"pid": 7}


class Brain:
    cloud = False

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        return [0.1 for _ in labels]

    def resolve_reference(self, text: str) -> str:
        return "NONE"


def screen() -> Snapshot:
    return Snapshot(app={"pid": 7, "name": "Browser"}, window="Browser",
                    binding=Binding(window="a window"))


def router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)


def test_a_line_the_rules_issued_is_not_vetoed_by_the_review() -> None:
    review = IntentReview(screen)
    review.begin(Brain(), Reader(), REQUEST, "en")
    steps = [Step(0, "search", READY, FIRST, "search the news"),
             Step(1, "open", READY, SECOND, "open example")]

    review.prepare(steps, router())

    assert review.allows(Action("open_url", text="https://example.com"), None) is True


class NamingBrain(Brain):
    def __init__(self, name: str) -> None:
        self.name = name

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        return [0.9 if label == self.name else 0.4 for label in labels]


def _allows_pressing_the_row(cell_frame: list[float]) -> bool:
    row = Element(1, "AXRow", "row", "alpha.txt | 7 bytes | Text", handle="row", frame=[0, 40, 400, 20])
    cell = Element(2, "AXCell", "cell", "alpha.txt", handle="cell", frame=cell_frame)

    return _allows_pressing_the_first([row, cell], "rename the file alpha.txt", "alpha.txt")


def _allows_pressing_the_first(elements: list[Element], request: str, name: str) -> bool:
    listed = Snapshot(app={"pid": 7, "name": "Files"}, window="Files", elements=elements,
                      binding=Binding(window="a window"))
    review = IntentReview(lambda: listed)
    review.begin(NamingBrain(name), Reader(), request, "en")
    review.prepare([Step(0, "press", BRAIN, None, request)], router())

    return review.allows(Action("press", target=1), listed)


def test_a_row_is_the_same_control_as_the_cell_that_names_it() -> None:
    assert _allows_pressing_the_row([0, 40, 100, 20])


def test_a_row_is_vetoed_when_the_named_control_is_somewhere_else() -> None:
    assert not _allows_pressing_the_row([0, 80, 100, 20])


def test_a_row_is_vetoed_when_the_request_names_a_button_inside_it() -> None:
    row = Element(1, "AXRow", "row", "alpha.txt | Share", handle="row", frame=[0, 40, 400, 20])
    button = Element(2, "AXButton", "button", "Share", handle="share", frame=[340, 40, 40, 20])

    assert not _allows_pressing_the_first([row, button], "press share", "Share")


def test_a_control_is_not_vetoed_for_a_request_that_asks_for_a_result_and_not_for_a_control() -> None:
    cell = Element(1, "AXTextField", "textfield", "Row 1, column 1", handle="cell", frame=[0, 40, 40, 40])
    title = Element(2, "AXButton", "button", "Sudoku", handle="title", frame=[0, 0, 80, 20])
    listed = Snapshot(app={"pid": 7, "name": "Browser"}, window="Page", elements=[cell, title],
                      binding=Binding(window="a window"))

    def allows(request: str) -> bool:
        review, rules = IntentReview(lambda: listed), router()
        review.begin(NamingBrain("Sudoku"), Reader(), request, "en")
        review.prepare(rules.parse(request, "en", final=True), rules)

        return review.allows(Action("type", target=1, text="5"), listed)

    assert allows("solve the sudoku")
    assert not allows("press sudoku")


class CountingBrain(NamingBrain):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.asked = 0

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        self.asked += 1
        return super().similarities(text, labels)


@pytest.mark.parametrize(("intent", "named", "is_allowed", "asked"), [
    ("press", "Archive", False, 1),
    ("press", "Drafts", True, 0),
    ("task", "Archive", True, 0),
])
def test_the_encoder_is_asked_only_when_the_request_may_name_another_control(
        intent: str, named: str, is_allowed: bool, asked: int) -> None:
    shown = Snapshot(app={"pid": 7, "name": "Mail"}, window="Inbox", elements=[
        Element(number, "AXButton", "button", label, handle=label, frame=[10, 40 * number, 80, 30])
        for number, label in enumerate(("Reply", named), 1)])
    brain = CountingBrain(named)
    review = IntentReview(lambda: shown)
    review.begin(brain, Reader(), "press archive", "en")
    review.steps = [Step(0, intent, BRAIN, None, "press archive")]

    assert review.allows(Action("press", target=1), shown) is is_allowed
    assert brain.asked == asked
