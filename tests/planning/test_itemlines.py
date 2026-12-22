from __future__ import annotations

import pytest

from runtime.items.limits import ALL_CHARACTERS, FEWEST_CHARACTERS, MOST_CHARACTERS
from runtime.privacy import has_sensitive_content
from runtime.snapshot import Projection, Snapshot
from tests.support.itempages import button, controls, group, page, text


def people(*names: str, step: int = 18) -> Snapshot:
    """A page with one row for each of these, and a button of the same name in all of them."""
    rows = [group(text(name, frame=[200, 60 + step * index, 400, 14]),
                  button("Actions", frame=[700, 60 + step * index, 60, 14]),
                  frame=[200, 60 + step * index, 600, 14]) for index, name in enumerate(names)]

    return page(text("Responders"), *rows)


def many(count: int) -> list[str]:
    return [f"Person number {index} of the traffic team of the north" for index in range(count)]


@pytest.mark.parametrize("projection", [Projection(), Projection(private=True), Projection(private=True, values=True)])
def test_only_a_planner_that_sees_content_is_told_the_item(projection: Projection) -> None:
    shown = people("Ana Lopez", "Bo Reyes").render(projection)

    assert shown.count(" button") == 2 and " in " not in shown


def test_the_plain_form_keeps_the_name_as_the_page_wrote_it() -> None:
    rows = page(*(group(text(name), button(f"Actions — menu-req_{index}")) for index, name in enumerate(("Ana", "Bo Reyes"))))

    assert controls(rows, Projection()) == ['button "Actions — menu-req_0"', 'button "Actions — menu-req_1"']
    assert [element.label for element in rows.elements] == ["Actions — menu-req_0", "Actions — menu-req_1"]


def test_the_words_of_the_screen_in_an_item_cannot_close_its_quotes() -> None:
    assert 'button "Actions" in "Bo \\"done\\" Reyes"' in controls(people("Ana Lopez", 'Bo "done" Reyes'))


@pytest.mark.parametrize("count, most", [(3, MOST_CHARACTERS), (52, ALL_CHARACTERS // 52), (150, FEWEST_CHARACTERS)])
def test_the_words_of_each_item_are_fewer_in_a_long_list(count: int, most: int) -> None:
    items = [element.item for element in people(*many(count), step=5).elements]

    assert len(items) == count and all(0 < len(item) <= most for item in items)


def test_sensitive_words_of_an_item_make_the_screen_sensitive() -> None:
    screen = people("Ana Lopez", "Bank password")
    screen.texts.clear()

    assert has_sensitive_content(screen)
