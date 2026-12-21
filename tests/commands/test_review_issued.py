"""A line the router itself chose for a request is not vetoed by the review of that same request.

No Mac: the review reads a fake screen and a fake brain, and the snapshot carries a binding the
reader no longer matches, which is exactly the state a page that is still loading produces.
"""
from __future__ import annotations

from runtime.actions import Action
from runtime.binding import Binding
from runtime.fast import READY, Router, Step
from runtime.intent_review import IntentReview
from runtime.snapshot import Snapshot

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
