import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, REFUSED, STOPPED
from runtime.safety import AllowAll, DenyAll, StopFlag

from tests.support.namefakes import (FIELD, FINDER, MUSIC, NAME, FakeAX, FakeReader, Quiet, QuietAndSecure,
                                     WatchingTakeover, a_name_field, page, type_the_name)


class StoppingAfterAValueRead(FakeAX):
    """A backend that reports the user stopped as soon as the field's value is read."""

    def __init__(self, stop: StopFlag) -> None:
        super().__init__()
        self.stop = stop

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXValue":
            self.stop.set()

        return super().attr_raw(handle, name)


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def sent() -> list[tuple[str, str]]:
    return []


@pytest.fixture
def pinned(sent):
    reader = FakeReader()
    reader.sent = sent
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    return reader


def test_a_bare_type_into_the_field_behind_is_written_and_read_back(pinned, sent):
    a_name_field(pinned)

    result = type_the_name(pinned)

    assert result.status == DONE
    assert result.detail == f'the focused field now holds "{NAME}"'
    assert (FIELD, "AXValue", NAME) in pinned.ax.sets and sent == []


def test_the_write_happens_while_the_users_hand_is_watched(pinned, sent):
    a_name_field(pinned)
    watcher = WatchingTakeover()

    result = Quiet(pinned, AllowAll(), takeover=watcher).run(parse_line(f'type "{NAME}"'), page(), "es")

    assert result.status == DONE and watcher.calls == 1


def test_secure_input_keeps_the_text_on_the_normal_typing_path(pinned, sent):
    a_name_field(pinned)

    result = type_the_name(pinned, QuietAndSecure)

    assert result.status == DONE and sent == [("type", NAME)]
    assert not [change for change in pinned.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_secure_live_field_is_never_written(pinned, sent):
    a_name_field(pinned)
    pinned.ax.nodes[FIELD]["AXSubrole"] = "AXSecureTextField"

    assert type_the_name(pinned).status == FAILED
    assert sent == []
    assert not [change for change in pinned.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


@pytest.mark.parametrize("role", ["AXSearchField", "AXComboBox", "AXTextField"])
def test_ordinary_fields_behind_are_written_through_accessibility(pinned: FakeReader, sent, role: str) -> None:
    a_name_field(pinned)
    pinned.ax.nodes[FIELD].update(AXRole=role, AXParent="toolbar")

    assert type_the_name(pinned).status == DONE
    assert sent == [] and (FIELD, "AXValue", NAME) in pinned.ax.sets


def test_a_field_that_does_not_read_back_is_not_typed_again(pinned, sent):
    a_name_field(pinned)
    pinned.ax.ignored.add("AXValue")

    result = type_the_name(pinned)

    assert result.status == FAILED and result.detail == "the focused field did not take the text"
    assert sent == [] and (FIELD, "AXValue", NAME) in pinned.ax.sets


def test_the_apps_focused_field_in_another_window_is_not_written(pinned, sent):
    a_name_field(pinned, handle="other", window="other")

    result = type_the_name(pinned)

    assert result.status == DONE and sent == [("type", NAME)]
    assert not [change for change in pinned.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_stop_during_the_reads_never_writes_the_field(sent):
    stop = StopFlag()
    reader = FakeReader()
    reader.sent = sent
    reader.ax = StoppingAfterAValueRead(stop)
    reader.ax.front_pid = FINDER["pid"]
    reader.ax.nodes[f"app{FINDER['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    a_name_field(reader)
    executor = Quiet(reader, AllowAll())
    executor.stop = stop

    result = executor.run(parse_line(f'type "{NAME}"'), page(), "es")

    assert result.status == STOPPED and sent == []
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_enter_goes_through_the_normal_key_path(pinned, sent):
    a_name_field(pinned)

    result = Quiet(pinned, AllowAll()).run(parse_line("key return"), page(), "es")

    assert result.status == DONE and sent == [("press", "return")]


def test_escape_goes_through_the_normal_key_path(pinned, sent):
    a_name_field(pinned)

    result = Quiet(pinned, AllowAll()).run(parse_line("key escape"), page(), "en")

    assert result.status == DONE and sent == [("press", "escape")]


def test_with_no_target_pinned_the_name_is_typed_at_the_field(sent):
    reader = FakeReader()
    reader.sent = sent
    reader.ax.nodes.setdefault(f"app{FINDER['pid']}", {})
    a_name_field(reader)

    result = type_the_name(reader)

    assert result.status == DONE and sent == [("type", NAME)]
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_an_unapproved_password_is_not_written_or_typed(pinned: FakeReader) -> None:
    a_name_field(pinned)

    result = QuietAndSecure(pinned, DenyAll()).run(parse_line('type "example"'), page(), "en")

    assert result.status == REFUSED and not pinned.sent
    assert not [change for change in pinned.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_terminal_typing_still_requires_confirmation(pinned: FakeReader) -> None:
    a_name_field(pinned)
    terminal = dict(FINDER, name="Terminal", bundle_id="com.apple.Terminal", path="/Terminal.app")
    pinned.records[terminal["pid"]] = terminal
    pinned.ax.front_pid = terminal["pid"]
    assert command_target.pin_window(pinned) is not None
    pinned.ax.front_pid = MUSIC["pid"]

    result = Quiet(pinned, DenyAll()).run(parse_line('type "example"'), Snapshot(app=terminal), "en")

    assert result.status == REFUSED and not pinned.sent and not pinned.ax.sets
