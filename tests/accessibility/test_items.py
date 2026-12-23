from __future__ import annotations

import pytest

from tests.support.itempages import WINDOW, button, controls, group, node, page, text


def message(author: str, says: str, identifier: str) -> dict:
    return group(button(f"Ban {author}"), button(f"Delete message — delete-msg_{identifier}"), button(author), text(":"),
                 text(says))


def test_a_control_of_every_message_says_who_wrote_it_and_what() -> None:
    chat = page(message("Dune", "I usually take the outside line", "01a"), message("Marsh", "hi folks", "01b"),
                message("Dune", "cut across the grass", "01c"), message("Reed", "nice course", "01d"))

    assert [line for line in controls(chat) if "Delete" in line] == [
        'button "Delete message" in "Dune | I usually take the outside line"',
        'button "Delete message" in "Marsh | hi folks"',
        'button "Delete message" in "Dune | cut across the grass"',
        'button "Delete message" in "Reed | nice course"',
    ]


def test_a_name_that_only_one_control_has_is_written_as_before() -> None:
    chat = page(message("Dune", "hi", "01a"), message("Reed", "nice course", "01b"), button("Send — send-now_1"))

    shown = controls(chat)

    assert 'button "Ban Reed"' in shown and 'button "Reed"' in shown and 'button "Send — send-now_1"' in shown


def test_the_words_every_item_has_are_left_out_and_initials_are_no_name() -> None:
    people = page(*(group(text(initials), text(name), text("Pending"), button("Actions"))
                    for initials, name in (("SF", "Samir Farah"), ("PD", "Pia Dorr"), ("NL", "Nell Linden"))))

    assert controls(people) == ['button "Actions" in "Samir Farah"', 'button "Actions" in "Pia Dorr"',
                                'button "Actions" in "Nell Linden"']


def test_the_heading_over_a_control_tells_it_apart() -> None:
    days = [node("AXHeading", "", text(child), frame=[200, 150 + 100 * index, 300, 20])
            for index, child in enumerate(("Callum (age 7)", "Nico (age 12)"))]
    boxes = [node("AXCheckBox", f"Full day — box-{index}", frame=[200, 200 + 100 * index, 20, 20]) for index in (0, 1)]

    assert controls(page(group(days[0], boxes[0], days[1], boxes[1]))) == [
        'checkbox "Full day" in "Callum (age 7)"', 'checkbox "Full day" in "Nico (age 12)"']


def test_a_part_of_a_form_tells_its_options_apart() -> None:
    def part(title: str, *options: str) -> dict:
        return group(text(title), *(group(text(option), node("AXCheckBox", option)) for option in options))

    shown = controls(page(group(part("Arm modes", "Away", "Night"), part("Bypass automatically", "Away", "Night"))))

    assert shown == ['checkbox "Away" in "Arm modes"', 'checkbox "Night" in "Arm modes"',
                     'checkbox "Away" in "Bypass automatically"', 'checkbox "Night" in "Bypass automatically"']


def test_the_texts_drawn_in_the_same_line_are_the_item_when_nothing_holds_it() -> None:
    places = [("Gift note", 200), ("Internal note", 240)]
    names = [text(name, frame=[200, top, 100, 20]) for name, top in places]
    edits = [button("Edit", frame=[700, top, 40, 20]) for _, top in places]

    assert controls(page(group(*edits, *names))) == ['button "Edit" in "Gift note"', 'button "Edit" in "Internal note"']


@pytest.mark.parametrize("title", [[], [text("Notes", frame=[200, 100, 90, 20])]])
def test_a_text_that_may_belong_to_either_control_is_given_to_none(title: list[dict]) -> None:
    mixed = group(*title, button("Edit", frame=[200, 200, 40, 20]), text("First", frame=[200, 300, 90, 20]),
                  button("Edit", frame=[200, 400, 40, 20]), text("Second", frame=[200, 500, 90, 20]))

    assert controls(page(mixed)) == ['button "Edit"', 'button "Edit"']


def test_an_answer_inside_a_comment_does_not_take_its_words() -> None:
    answer = group(text("Bo Reyes"), text("I agree"), group(button("Reply")))
    comment = group(group(text("Ana Lopez"), text("The new course is great")), group(button("Reply")), group(answer))

    assert controls(page(comment)) == ['button "Reply" in "Ana Lopez | The new course is great"',
                                       'button "Reply" in "Bo Reyes | I agree"']


def test_two_items_that_begin_the_same_show_first_what_sets_them_apart() -> None:
    rows = [group(text("Database latency over the limit in the north region of the shop"), text(hour), button("Open"))
            for hour in ("10:32", "11:05")]

    assert [line.partition(" in ")[2][:9] for line in controls(page(*rows, group(text("Other"), button("Open"))))] == [
        '"10:32 | ', '"11:05 | ', '"Other"']


def test_a_name_that_already_says_the_item_is_not_told_twice() -> None:
    cart = page(*(group(text(site), text("$38.00"), button(f"Remove — {site} $38.00")) for site in ("Site 008", "Site 044")))

    assert controls(cart) == ['button "Remove — Site 008 $38.00"', 'button "Remove — Site 044 $38.00"']


def test_what_a_secure_field_holds_is_never_the_words_of_an_item() -> None:
    rows = [group(node("AXTextField", secret, text(secret), AXSubrole="AXSecureTextField"), text(name), button("Show"))
            for name, secret in (("Mail", "hunter two"), ("Bank", "swordfish"))]

    shown = [line for line in controls(page(*rows)) if line.startswith("button")]

    assert shown == ['button "Show" in "Mail"', 'button "Show" in "Bank"']


def test_a_control_alone_in_a_long_part_of_the_page_is_told_by_what_is_near_it() -> None:
    def part(title: str, near: str) -> dict:
        return group(text(title), *(text(f"{title} line {index}") for index in range(12)), group(text(near), button("Edit")))

    assert controls(page(part("Shipping", "Oak Street"), part("Billing", "Elm Street"))) == [
        'button "Edit" in "Oak Street"', 'button "Edit" in "Elm Street"']


def test_controls_that_nothing_tells_apart_are_written_by_their_name_alone() -> None:
    assert controls(page(group(button("Edit")), group(button("Edit")))) == ['button "Edit"', 'button "Edit"']


def flat_cards(*names: str, top: int = 100, first: list[dict] | None = None) -> dict:
    """The cards of a shop as a browser gives them: title, price and button of each one after another, held by nothing.

    The button of a card that is out of view is not among them.
    """
    parts = list(first or [])
    for index, name in enumerate(names):
        at = top + 100 * index
        title, price = [200, at, 90, 20], [200, at + 25, 40, 20]
        parts += [group(text(name, frame=title), frame=title), group(text(f"${index + 10}", frame=price), frame=price)]
        parts += [button("Add to cart", frame=[200, at + 50, 90, 20])] if WINDOW[1] < at < WINDOW[1] + WINDOW[3] else []

    return group(*parts, frame=[200, top, 300, 100 * len(names)])


def test_the_button_of_each_flat_card_says_its_product_under_the_heading_of_the_page() -> None:
    heading = [text("Kitchen shop"), text("Free delivery over $50")]

    assert controls(page(flat_cards("Blue mug", "Green mug", "Tea towel", "Apron", first=heading))) == [
        'button "Add to cart" in "Blue mug"', 'button "Add to cart" in "Green mug"',
        'button "Add to cart" in "Tea towel"', 'button "Add to cart" in "Apron"']


def test_cards_that_are_out_of_view_give_their_words_to_no_button() -> None:
    names = [f"Product {letter}" for letter in "ABCDEFGHIJKL"]

    assert controls(page(flat_cards(*names, top=-100))) == [
        f'button "Add to cart" in "Product {letter}"' for letter in "CDEFGHI"]


def test_words_that_follow_their_control_are_not_given_to_the_next_one() -> None:
    parts = [text("Notes", frame=[200, 60, 90, 20])]
    for index in range(4):
        at = 100 + 100 * index
        parts += [button("Edit", frame=[200, at, 40, 20]), text(f"Note {index}", frame=[200, at + 25, 90, 20])]

    assert controls(page(group(*parts))) == ['button "Edit"'] * 4
