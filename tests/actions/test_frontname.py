from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.safety import AllowAll

from tests.support.namefakes import FIELD, FINDER, NAME, FakeReader, Quiet, a_name_field, read


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def in_front():
    reader = FakeReader()
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None
    return reader


def test_a_name_for_the_field_in_front_is_written_through_accessibility(in_front):
    a_name_field(in_front)

    result = Quiet(in_front, AllowAll()).run(parse_line(f'type "{NAME}"'), read(), "es")

    assert result.status == DONE and result.detail == "named in its window"
    assert (FIELD, "AXValue", NAME) in in_front.ax.sets and in_front.sent == []


def test_return_on_the_field_in_front_is_confirmed_where_it_is(in_front):
    a_name_field(in_front)

    result = Quiet(in_front, AllowAll()).run(parse_line("key return"), read(), "es")

    assert result.status == DONE and result.detail == "confirmed in its window"
    assert (FIELD, "AXConfirm") in in_front.ax.AS.performed and in_front.sent == []


def test_escape_on_the_field_in_front_is_cancelled_where_it_is(in_front):
    a_name_field(in_front)

    result = Quiet(in_front, AllowAll()).run(parse_line("key escape"), read(), "en")

    assert result.status == DONE and result.detail == "cancelled in its window"
    assert (FIELD, "AXCancel") in in_front.ax.AS.performed and in_front.sent == []


def test_a_key_on_a_field_in_front_that_takes_no_action_is_sent_as_a_key(in_front):
    a_name_field(in_front, actions=())

    result = Quiet(in_front, AllowAll()).run(parse_line("key escape"), read(), "en")

    assert result.status == DONE and in_front.sent == [("press", "escape")]


def test_a_name_field_in_another_window_is_never_written_while_the_app_is_in_front(in_front):
    a_name_field(in_front, handle="other", window="other")

    result = Quiet(in_front, AllowAll()).run(parse_line(f'type "{NAME}"'), read(), "es")

    assert result.status == FAILED and in_front.sent == []
    assert not [change for change in in_front.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_name_field_in_front_that_takes_no_commit_is_typed_as_a_key(in_front: FakeReader) -> None:
    a_name_field(in_front, actions=())

    result = Quiet(in_front, AllowAll()).run(parse_line(f'type "{NAME}"'), read(), "es")

    assert result.status == DONE and in_front.sent == [("type", NAME)]
    assert not [change for change in in_front.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_return_confirms_the_name_field_the_app_focuses_at_dispatch(in_front: FakeReader) -> None:
    a_name_field(in_front, handle="first")
    in_front.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = "second"
    in_front.ax.nodes["second"] = {"AXRole": "AXTextField", "AXValue": "otra", "AXWindow": "win", "AXParent": "cell"}
    in_front.ax.AS.actions["second"] = ["AXConfirm"]
    executor = Quiet(in_front, AllowAll())

    confirmed = executor._confirm_in_its_window(parse_line("key return"))

    assert confirmed is not None and confirmed.detail == "confirmed in its window"
    assert in_front.ax.AS.performed == [("second", "AXConfirm")]


def test_a_return_never_confirms_a_field_that_is_not_a_name_field(in_front: FakeReader) -> None:
    a_name_field(in_front, handle="field")
    in_front.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = "plain"
    in_front.ax.nodes["plain"] = {"AXRole": "AXTextField", "AXValue": "otra", "AXWindow": "win", "AXParent": "toolbar"}
    in_front.ax.AS.actions["plain"] = ["AXConfirm"]
    executor = Quiet(in_front, AllowAll())

    confirmed = executor._confirm_in_its_window(parse_line("key return"))

    assert confirmed is None and in_front.ax.AS.performed == []
