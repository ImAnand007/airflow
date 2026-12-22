from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.actions import parse_line
from runtime.fast import config
from runtime.moving.rules import goes_at_once
from runtime.safety import DenyAll
from runtime.snapshot import Element
from tests.moving.worlds import page

HANDS = SimpleNamespace(reader=None, confirmer="direct", review=None, point_origin=None)
FIELD = Element(2, "AXTextField", "textfield", "Name", frame=[10.0, 200.0, 200.0, 30.0], focused=True, in_web=True,
                handle="field")
BUTTON = Element(2, "AXButton", "button", "Buy", frame=[500.0, 300.0, 80.0, 30.0], in_web=True, handle="buy")


@pytest.mark.parametrize("line", ["key down", "key space", "key a", "key shift+a", "press #1 200 200", "open #1 200 200"])
def test_a_bare_key_and_a_click_on_what_is_drawn_go_at_once(line: str) -> None:
    assert goes_at_once(parse_line(line), page(), HANDS)


@pytest.mark.parametrize("line", ["key cmd+w", "key ctrl+a", "key delete", "key enter", "press #1", "press #2",
                                  "menu #1 200 200", 'type "a"', "drag #1 10 10 40 40", "scroll down", "press #1 200 9000"])
def test_a_line_with_a_risk_or_another_reach_keeps_every_check(line: str) -> None:
    assert not goes_at_once(parse_line(line), page(BUTTON), HANDS)


def test_a_key_that_a_text_field_would_take_keeps_every_check() -> None:
    assert not goes_at_once(parse_line("key a"), page(FIELD), HANDS)


def test_a_click_where_a_control_is_listed_keeps_every_check() -> None:
    assert not goes_at_once(parse_line("press #1 520 190"), page(BUTTON), HANDS)
    assert goes_at_once(parse_line("press #1 700 190"), page(BUTTON), HANDS)


@pytest.mark.parametrize("over", [{"dialog": "sheet"}, {"context_menu": True}, {"scope": "sheet"}])
def test_nothing_goes_at_once_under_a_dialog_or_a_menu(over: dict[str, object]) -> None:
    assert not goes_at_once(parse_line("key down"), page(**over), HANDS)


def test_a_click_is_asked_about_when_the_person_confirms_actions() -> None:
    hands = SimpleNamespace(reader=None, confirmer=DenyAll(), review=None, point_origin=None)

    assert not goes_at_once(parse_line("press #1 200 200"), page(), hands)


def test_the_strict_guards_keep_every_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "guards", {"strict": True})

    assert not goes_at_once(parse_line("key down"), page(), HANDS)


@pytest.mark.parametrize("allows", [True, False])
def test_a_command_whose_request_is_reviewed_goes_at_once_with_what_the_review_allows(allows: bool) -> None:
    review = SimpleNamespace(allows=lambda action, snapshot: allows)
    hands = SimpleNamespace(reader=None, confirmer="direct", review=review, point_origin=None)

    assert goes_at_once(parse_line("key down"), page(), hands) is allows
