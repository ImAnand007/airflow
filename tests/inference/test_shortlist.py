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

    assert ids == ([49] if attribute == "offscreen" else [1, 2, 49])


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


@pytest.mark.parametrize("digits", ["1" * 500, "0123456789" * 50, "٠١٢٣٤٥٦٧٨٩" * 50],
                         ids=["single", "repeated", "localized"])
def test_repeated_digits_do_not_expand_the_shortlist_without_limit(digits: str) -> None:
    elements = [Element(index, "AXButton", "button", digit) for index, digit in enumerate(digits, 1)]

    ids = EqualLabels().top(Snapshot({}, elements=elements), "Example", k=8)

    assert ids == list(range(1, max(8, len(set(digits))) + 1))


@pytest.mark.parametrize("limit", [2, 8])
def test_offscreen_copies_do_not_compete_with_a_visible_match(limit: int) -> None:
    buttons = [Element(1, "AXButton", "button", "Open", offscreen=True),
               Element(2, "AXButton", "button", "Open", offscreen=True),
               Element(3, "AXButton", "button", "Open")]
    page = Snapshot({}, elements=buttons)

    assert EqualLabels().top(page, "Open", k=limit) == [3]
    assert EqualLabels().top(page, "Open", k=limit, keep=(1,)) == [1, 3]


def test_preserve_a_distinct_offscreen_target_and_one_with_a_different_shortcut() -> None:
    buttons = [Element(1, "AXButton", "button", "Open", offscreen=True, shortcut="cmd+o"),
               Element(2, "AXButton", "button", "Edit", offscreen=True),
               Element(3, "AXButton", "button", "Open")]

    assert EqualLabels().top(Snapshot({}, elements=buttons), "Open") == [1, 2, 3]
