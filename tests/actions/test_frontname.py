from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.executor import DONE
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

    assert result.status == DONE and result.detail == f'the focused field now holds "{NAME}"'
    assert (FIELD, "AXValue", NAME) in in_front.ax.sets and in_front.sent == []


def test_return_on_the_field_in_front_is_sent_as_a_key(in_front):
    a_name_field(in_front)

    result = Quiet(in_front, AllowAll()).run(parse_line("key return"), read(), "es")

    assert result.status == DONE and in_front.sent == [("press", "return")]
    assert in_front.ax.AS.performed == []


def test_escape_on_the_field_in_front_is_sent_as_a_key(in_front):
    a_name_field(in_front)

    result = Quiet(in_front, AllowAll()).run(parse_line("key escape"), read(), "en")

    assert result.status == DONE and in_front.sent == [("press", "escape")]
    assert in_front.ax.AS.performed == []


def test_the_apps_focused_field_is_written_whatever_window_it_names(in_front):
    a_name_field(in_front, handle="other", window="other")

    result = Quiet(in_front, AllowAll()).run(parse_line(f'type "{NAME}"'), read(), "es")

    assert result.status == DONE and in_front.sent == []
    assert ("other", "AXValue", NAME) in in_front.ax.sets


def test_a_field_in_front_that_takes_no_commit_is_still_written(in_front: FakeReader) -> None:
    a_name_field(in_front, actions=())

    result = Quiet(in_front, AllowAll()).run(parse_line(f'type "{NAME}"'), read(), "es")

    assert result.status == DONE and in_front.sent == []
    assert (FIELD, "AXValue", NAME) in in_front.ax.sets
