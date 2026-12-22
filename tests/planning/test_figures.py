from __future__ import annotations

from runtime.figures import LEAD, MOST_FIGURES, MOST_VALUES, Figures


def _told(*reads: list[str]) -> list[str]:
    figures = Figures()
    for texts in reads:
        figures.see(texts)

    return figures.note().splitlines()


def test_a_value_that_lasted_less_than_a_turn_is_told_under_its_name() -> None:
    told = _told(["Bid", "28.84", "WIND", "ABCD 070 08"], ["Bid", "29.03", "WIND", "ABCD 010 21"],
                 ["Bid", "28.86", "WIND", "ABCD 010 21"])

    assert told == [LEAD, "WIND: ABCD 070 08 -> ABCD 010 21", "Bid: 28.84 -> 29.03 -> 28.86"]


def test_nothing_is_told_of_figures_that_stay_of_hours_or_of_what_cannot_be_told_apart() -> None:
    alike = [["Closed", str(second), "Closed", str(second + 1)] for second in range(2)]

    assert _told(["Bid", "28.84"], ["Bid", "28.84"]) == []
    assert _told(["Local time", "9:41:02 AM"], ["Local time", "9:41:03 AM"]) == []
    assert _told(*alike) == []


def test_the_figures_are_few_and_the_latest() -> None:
    names = [f"Sensor {'x' * place}" for place in range(MOST_FIGURES + 3)]
    told = _told(*([text for name in names for text in (name, str(turn))] for turn in range(MOST_VALUES + 4)))

    assert len(told) == MOST_FIGURES + 1
    assert told[-1] == f"{names[-1]}: 4 -> 5 -> 6 -> 7 -> 8"


def test_an_action_of_the_task_starts_the_figures_again() -> None:
    figures = Figures()
    figures.see(["Quantity", "0"])
    figures.forget()
    figures.see(["Quantity", "100"])

    assert figures.note() == ""
