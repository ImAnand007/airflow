from __future__ import annotations

import pytest

from runtime import treediff
from runtime.historyprivacy import named
from runtime.items.limits import ALL_CHARACTERS, FEWEST_CHARACTERS, MOST_CHARACTERS
from runtime.privacy import has_sensitive_content
from runtime.request import task_screen_text
from runtime.snapshot import Projection, Snapshot
from tests.support.itempages import PLANNER, button, controls, group, page, text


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


def test_a_text_that_an_item_says_whole_is_not_written_twice() -> None:
    long = "Remember to bring the keys of the storage room and the spare battery"
    screen = people("Ana Lopez", long)

    texts = next(line for line in screen.render(PLANNER).splitlines() if line.startswith("text: "))

    assert "Responders" in texts and long in texts and "Ana Lopez" not in texts
    assert "Ana Lopez" in screen.render(Projection())


def test_the_words_of_the_screen_in_an_item_cannot_close_its_quotes() -> None:
    assert 'button "Actions" in "Bo \\"done\\" Reyes"' in controls(people("Ana Lopez", 'Bo "done" Reyes'))


def test_a_large_screen_keeps_the_control_of_every_item_in_view() -> None:
    shown = task_screen_text(people(*many(40)), False, True, None, "page person number 31")

    assert shown.count('button "Actions" in "Person number') == 40


def test_a_large_screen_keeps_two_of_the_controls_that_nothing_tells_apart() -> None:
    twins = page(*(button("Actions", frame=[200 + 80 * (index % 9), 60 + 50 * (index // 9), 30, 14]) for index in range(70)))

    assert task_screen_text(twins, False, True, None, "open the actions").count('button "Actions"') == 2


def test_out_of_view_the_item_the_command_names_is_the_one_that_is_kept() -> None:
    screen = people(*many(70), step=5)
    for element in screen.elements:
        element.offscreen = True

    shown = task_screen_text(screen, False, True, None, "page person number 31 of the team")

    assert shown.count('button "Actions"') == 2 and 'in "Person number 31 ' in shown


@pytest.mark.parametrize("count, most", [(3, MOST_CHARACTERS), (52, ALL_CHARACTERS // 52), (150, FEWEST_CHARACTERS)])
def test_the_words_of_each_item_are_fewer_in_a_long_list(count: int, most: int) -> None:
    items = [element.item for element in people(*many(count), step=5).elements]

    assert len(items) == count and all(0 < len(item) <= most for item in items)


def test_the_history_says_which_of_the_controls_was_pressed() -> None:
    pressed = people("Ana Lopez", "Bo Reyes").get(2)

    assert named("press #2", pressed) == 'press #2 (button "Actions" in "Bo Reyes")'


def test_an_item_that_goes_is_told_as_that_one_and_not_as_the_last_of_its_name() -> None:
    before, after = people("Ana Lopez", "Bo Reyes", "Cy Young"), people("Bo Reyes", "Cy Young")

    changes = treediff.render(treediff.diff(before, after), after)

    assert '- button "Actions" in "Ana Lopez"' in changes and '- button "Actions" in "Cy' not in changes


def test_a_text_that_became_the_words_of_an_item_is_not_told_as_gone() -> None:
    before, after = people("Ana Lopez"), people("Ana Lopez", "Bo Reyes")

    changes = treediff.render(treediff.diff(before, after), after)

    assert '+ #1 button "Actions" in "Ana Lopez"' in changes and "texts:" not in changes


def test_sensitive_words_of_an_item_make_the_screen_sensitive() -> None:
    screen = people("Ana Lopez", "Bank password")
    screen.texts.clear()

    assert has_sensitive_content(screen)
