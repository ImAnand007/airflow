from __future__ import annotations

import pytest

from runtime.items.limits import MOST_UNNAMED
from runtime.snapshot import Projection
from tests.support.itempages import button, controls, group, page, text


def test_a_control_without_a_name_is_listed_by_its_place_and_the_item_it_is_in() -> None:
    row = group(text("LakePath"), text("Message held"), button(frame=[1000, 590, 24, 24]))
    held = page(group(text("Chat of the stream"), row))

    assert controls(held) == ['button "" in "LakePath | Message held" at x 912 y 552']


@pytest.mark.parametrize("attributes", [
    {"frame": [1000, 590, 400, 300]},
    {"frame": [1000, 590, 24, 2]},
    {"frame": [1000, 590, 0, 0]},
    {"frame": [1000, 845, 24, 24]},
    {"frame": [1000, 1590, 24, 24]},
    {"frame": [1000, 590, 24, 24], "AXSubrole": "AXIncrementArrow"},
])
def test_a_layer_a_hair_or_a_part_of_something_else_is_no_control(attributes: dict[str, object]) -> None:
    assert controls(page(group(text("LakePath"), button(**attributes)))) == []


def test_only_the_first_controls_without_a_name_are_listed() -> None:
    icons = [button(frame=[200 + 30 * index, 200, 24, 24]) for index in range(MOST_UNNAMED + 8)]

    assert len(controls(page(*icons))) == MOST_UNNAMED


@pytest.mark.parametrize("projection", [Projection(), Projection(private=True, values=True)])
def test_the_forms_without_values_do_not_list_it(projection: Projection) -> None:
    held = page(group(text("LakePath"), button(frame=[1000, 590, 24, 24])))

    assert controls(held, projection) == []
