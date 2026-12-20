import numpy as np
import pytest

from action.prefilter import Prefilter
from runtime.snapshot import Element, Snapshot


class EqualLabels(Prefilter):
    def __init__(self) -> None:
        self.ranked: list[str] = []

    def labels(self, texts: list[str]) -> np.ndarray:
        self.ranked = texts
        return np.ones((len(texts), 1), dtype=np.float32)

    def _embed(self, texts: list[str], prefix: str) -> np.ndarray:
        return np.ones((len(texts), 1), dtype=np.float32)


@pytest.mark.parametrize("attribute, unavailable", [("enabled", False), ("offscreen", True)])
def test_accessible_tie_wins_even_at_the_end_of_the_screen(attribute: str, unavailable: bool) -> None:
    buttons = [Element(index, "AXButton", "button", "Example") for index in range(1, 50)]
    for button in buttons[:-1]:
        setattr(button, attribute, unavailable)

    ids = EqualLabels().top(Snapshot({}, elements=buttons), "Example", k=3)

    assert ids == [1, 2, 49]


@pytest.mark.parametrize("limit", [1, 8])
def test_unnamed_retained_and_focused_elements_survive_both_paths(limit: int) -> None:
    elements = [Element(1, "AXButton", "button", "First"), Element(2, "AXGroup", "group", ""),
                Element(3, "AXButton", "button", "", focused=True), Element(4, "AXButton", "button", "Last")]

    ids = EqualLabels().top(Snapshot({}, elements=elements), "First", k=limit, keep=(2, 99))

    assert ids == ([1, 2, 3] if limit == 1 else [1, 2, 3, 4])


def test_matches_are_scored_once_per_kind_and_label_and_keep_every_candidate_id() -> None:
    buttons = [Element(index, "AXButton", "button", "Example") for index in range(1, 50)]
    buttons.append(Element(50, "AXLink", "link", "Example", focused=True))
    ranker = EqualLabels()

    assert ranker.top(Snapshot({}, elements=buttons), "Example", k=3, keep=(45,)) == [1, 2, 3, 45, 50]
    assert ranker.ranked == ["button Example", "link Example"]
