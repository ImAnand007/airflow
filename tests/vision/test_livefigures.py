from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime import livecontrol, pointchange
from runtime.pointrules import Evidence, Judged
from runtime.safety import Risk
from runtime.snapshot import Element


class Page:
    def __init__(self, *texts: str) -> None:
        self.texts = texts

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        """A control named by the texts inside it, as a page says it live."""
        inside = [{"AXRole": "AXStaticText", "AXValue": text} for text in self.texts]
        return {"AXChildren": inside} if "AXChildren" in names else {"AXRole": "AXButton"}


def named(kind: str, label: str) -> Element:
    return Element(1, "AXButton", kind, label, handle="control", in_web=True, child_derived=True)


@pytest.mark.parametrize(("kind", "planned", "live", "is_strict", "same"), [
    ("button", "Sell at 28.86", "Sell at 28.91", False, True), ("button", "Sell at 28.86", "Sell at 28.91", True, False),
    ("button", "Sell at 28.86", "Buy at 28.86", False, False), ("row", "Order 1001", "Order 1002", False, False),
    ("row", "Order 1001", "Order 1001", False, True), ("button", "28.86", "28.91", False, False),
])
def test_a_control_named_by_the_text_inside_it_is_the_same_while_only_its_figure_moves_on(
        kind: str, planned: str, live: str, is_strict: bool, same: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))

    assert livecontrol.still_same(Page(live), named(kind, planned)) is same


def judged(words: str, risk: str = "", point: tuple[float, float] = (50.0, 50.0)) -> Judged:
    return Judged(risk=Risk(risk, words) if risk else None, found=(Evidence(point, True, words, "", ""),))


@pytest.mark.parametrize("is_strict", [False, True])
def test_a_point_is_clicked_although_the_figure_read_at_it_moved_on(is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))

    assert bool(pointchange.change_reason(judged("Buy at 28.86", "pay"), judged("Buy at 28.91", "pay"))) is is_strict


@pytest.mark.parametrize("now", [
    judged("Sell at 28.86", "pay"), judged("Buy at 28.86"), judged("Buy at 28.86", "send"), Judged(), Judged(failure="gone"),
    judged("Buy at 28.86", "pay", (60.0, 50.0)),
])
def test_a_point_with_something_else_at_it_is_not_clicked(now: Judged) -> None:
    assert pointchange.change_reason(judged("Buy at 28.86", "pay"), now)
