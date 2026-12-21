from __future__ import annotations

import pytest

from runtime.host import windowid


class Answers:
    def __init__(self, value: object) -> None:
        self.value = value

    def window_id(self, window: object) -> object:
        return self.value


class NoAnswer:
    pass


def test_an_accessibility_layer_that_names_the_window_id_is_used() -> None:
    assert windowid.window_id(Answers(12), "win") == 12


@pytest.mark.parametrize("value", [None, 0, -1, True])
def test_a_missing_or_invalid_window_id_is_unknown(value: object) -> None:
    assert windowid.window_id(Answers(value), "win") is None


def test_a_window_that_is_not_an_accessibility_element_is_unknown() -> None:
    assert windowid.window_id(NoAnswer(), "win") is None
