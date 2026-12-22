from __future__ import annotations

from types import SimpleNamespace

from runtime.actions import Action
from runtime.executor import Executor
from runtime.progress.answered import SAID, hint
from runtime.result import DONE, Result
from runtime.safety import Risk
from runtime.snapshot import Element, Snapshot
from tests.support.longtask_fakes import BoardSession, BusyReader, Planner

PAY, OTHER_WAY = 1, 2
REFUSAL = "Your payment could not be authorized. Try again or choose another payment method."
FORM = ("Checkout", "Card Number")


class Hands(Executor):
    """The real checks of a command that runs with no questions, over presses that touch nothing."""

    def __init__(self) -> None:
        super().__init__(BusyReader(), confirmer="direct")
        self.review = SimpleNamespace(allows=lambda action, snapshot: True)
        self.ran: list[int] = []

    def _control_attributes(self, element: Element) -> dict[str, object]:
        return {"AXRole": element.role, "AXTitle": element.label, "AXEnabled": True}

    def _do_press(self, action: Action, element: Element, snapshot: Snapshot, risk: Risk | None) -> Result:
        self.ran.append(action.target)

        return Result(DONE, action.line())


class Checkout(BoardSession):
    """A shop that thinks for one read about a payment, and then refuses it."""

    def __init__(self, *replies: str) -> None:
        super().__init__(Planner(replies))
        self.ex = Hands()
        self.reads_since_paid = 0

    def _read_front(self, heard: object) -> Snapshot:
        self.reads_since_paid += bool(self.ex.ran)
        texts = {0: FORM, 1: ("Checkout", "One moment")}.get(self.reads_since_paid, (*FORM, REFUSAL))

        return Snapshot(BusyReader().front(), "Shop", [
            Element(PAY, "AXButton", "button", "Continue", handle="continue", frame=[10.0, 10.0, 30.0, 30.0]),
            Element(OTHER_WAY, "AXButton", "button", "Another way", handle="other", frame=[50.0, 10.0, 30.0, 30.0]),
        ], texts=list(texts))


def test_a_reviewed_command_that_runs_directly_reaches_its_planner_with_the_refusal_quoted_last() -> None:
    shop = Checkout("press #1", "wait", "press #2", "done")

    shop.handle("pay for the class", "en", max_rounds=6)

    refused = next(turn for turn in shop.brain.turns if REFUSAL in turn["snap"].texts)
    assert shop.ex.ran == [PAY, OTHER_WAY]
    assert refused["history"][-1] == f'{SAID}"{REFUSAL}"'
    assert hint(refused["history"], refused["snap"])
