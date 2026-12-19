from contextlib import nullcontext

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, REFUSED, Executor
from runtime.safety import AllowAll, DenyAll

FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
          "path": "/System/Library/CoreServices/Finder.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51,
         "path": "/System/Applications/Music.app"}
NAME, FIELD = "nueva carpeta", "name"


class FakeAS:
    def __init__(self):
        self.actions = {}
        self.performed = []
        self.problem = 0

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        return -25205, None

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        return self.problem


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.ignored = set()
        self.AS = FakeAS()
        self.front_pid = 0

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name in self.ignored:
            return 0
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid):
        return f"app{int(pid)}"


class FakeReader:
    def __init__(self):
        self.sent = []
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (FINDER, MUSIC)}
        self.ax.front_pid = FINDER["pid"]

    def actual_front(self):
        return self.records.get(self.ax.front_pid, MUSIC)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()


class Quiet(Executor):
    def __init__(self, reader: FakeReader, confirmer: AllowAll | DenyAll, takeover=None) -> None:
        super().__init__(reader, confirmer, dry_run=True, takeover=takeover)
        self.dry_run = False

    def _opens_in_background(self) -> bool:
        return command_target.current() is not None

    def _type_text(self, text: str) -> bool:
        self.reader.sent.append(("type", text))
        return True

    def _press(self, combo: str) -> bool:
        self.reader.sent.append(("press", combo))
        return True

    @staticmethod
    def _secure() -> bool:
        return False


class QuietAndSecure(Quiet):
    @staticmethod
    def _secure() -> bool:
        return True


class WatchingTakeover:
    def __init__(self):
        self.calls = 0

    def acting(self):
        self.calls += 1
        return nullcontext()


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


def a_name_field(reader, actions=("AXConfirm", "AXCancel"), handle=FIELD, window="win", value="sin título"):
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = handle
    reader.ax.nodes[handle] = {"AXRole": "AXTextField", "AXValue": value, "AXWindow": window, "AXParent": "cell"}
    reader.ax.nodes["cell"] = {"AXRole": "AXCell"}
    reader.ax.AS.actions[handle] = list(actions)


def page():
    return Snapshot(app=dict(FINDER), elements=[])


def type_the_name(reader, executor_type=Quiet):
    return executor_type(reader, AllowAll()).run(parse_line(f'type "{NAME}"'), page(), "es")


def test_a_name_for_the_field_behind_is_written_through_accessibility_and_read_back(pinned, sent):
    a_name_field(pinned)

    result = type_the_name(pinned)

    assert result.status == DONE and result.detail == "named in its window"
    assert (FIELD, "AXValue", NAME) in pinned.ax.sets and sent == []


def test_an_edit_in_its_window_happens_while_the_users_hand_is_watched(pinned, sent):
    a_name_field(pinned)
    watcher = WatchingTakeover()

    result = Quiet(pinned, AllowAll(), takeover=watcher).run(parse_line(f'type "{NAME}"'), page(), "es")

    assert result.status == DONE and watcher.calls == 1


def test_return_on_that_field_is_confirmed_where_it_is_and_the_key_is_not_sent(pinned, sent):
    a_name_field(pinned)

    result = Quiet(pinned, AllowAll()).run(parse_line("key return"), page(), "es")

    assert result.status == DONE and result.detail == "confirmed in its window"
    assert (FIELD, "AXConfirm") in pinned.ax.AS.performed and sent == []


def test_a_confirm_the_field_says_it_takes_and_does_not_answer_is_not_sent_as_a_key(pinned, sent):
    a_name_field(pinned)
    pinned.ax.AS.problem = -25204

    result = Quiet(pinned, AllowAll()).run(parse_line("key return"), page(), "es")

    assert result.status == FAILED and result.detail == "the name was not confirmed in its window"
    assert sent == []


def test_a_name_field_in_another_window_of_the_same_app_is_never_written(pinned, sent):
    a_name_field(pinned, handle="other", window="other")

    result = type_the_name(pinned)

    assert result.status == FAILED and sent == []
    assert not [change for change in pinned.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_an_unsupported_name_editor_does_not_receive_keys(pinned, sent):
    a_name_field(pinned, actions=())

    result = type_the_name(pinned)

    assert result.status == FAILED and sent == []
    assert (FIELD, "AXValue", NAME) not in pinned.ax.sets


def test_a_name_the_field_does_not_read_back_is_cancelled_and_never_typed(pinned, sent):
    a_name_field(pinned)
    pinned.ax.ignored.add("AXValue")

    result = type_the_name(pinned)

    assert result.status == FAILED and result.detail == "the field did not take the name from its window"
    assert sent == [] and (FIELD, "AXCancel") in pinned.ax.AS.performed


def test_a_password_field_that_has_the_keyboard_is_typed_into_as_before(pinned, sent):
    a_name_field(pinned)

    result = type_the_name(pinned, QuietAndSecure)

    assert result.status == DONE and sent == [("type", NAME)]
    assert not [change for change in pinned.ax.sets if change[0] == FIELD]


def test_with_no_target_pinned_the_name_is_typed_as_before(sent):
    reader = FakeReader()
    reader.sent = sent
    reader.ax.nodes.setdefault(f"app{FINDER['pid']}", {})
    a_name_field(reader)

    result = type_the_name(reader)

    assert result.status == DONE and sent == [("type", NAME)]
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


@pytest.mark.parametrize("role", ["AXSearchField", "AXComboBox", "AXTextField"])
def test_ordinary_fields_use_normal_typing(pinned: FakeReader, role: str) -> None:
    a_name_field(pinned)
    pinned.ax.nodes[FIELD].update(AXRole=role, AXParent="toolbar")

    assert type_the_name(pinned).status == DONE
    assert pinned.sent == [("type", NAME)] and not pinned.ax.sets


def test_escape_cancels_only_the_pinned_editor(pinned: FakeReader) -> None:
    a_name_field(pinned)

    result = Quiet(pinned, AllowAll()).run(parse_line("key escape"), page(), "en")

    assert result.status == DONE and not pinned.sent
    assert pinned.ax.AS.performed == [(FIELD, "AXCancel")]


def test_an_unapproved_password_is_not_written_or_typed(pinned: FakeReader) -> None:
    a_name_field(pinned)

    result = QuietAndSecure(pinned, DenyAll()).run(parse_line('type "example"'), page(), "en")

    assert result.status == REFUSED and not pinned.sent and not pinned.ax.sets


def test_a_live_secure_subrole_never_falls_back_to_unapproved_keys(pinned: FakeReader) -> None:
    a_name_field(pinned)
    pinned.ax.nodes[FIELD]["AXSubrole"] = "AXSecureTextField"

    assert type_the_name(pinned).status == FAILED
    assert not pinned.sent and not pinned.ax.sets


def test_a_focus_change_during_capability_discovery_stops_the_write(pinned: FakeReader) -> None:
    class SwitchingFocus(FakeAS):
        def AXUIElementCopyActionNames(self, handle: str, output: None) -> tuple[int, list[str]]:
            pinned.ax.nodes[pinned.ax.app_element(FINDER["pid"])]["AXFocusedWindow"] = "other"
            return 0, ["AXConfirm"]

    pinned.ax.AS = SwitchingFocus()
    a_name_field(pinned)

    assert type_the_name(pinned).status == FAILED
    assert not pinned.sent and not pinned.ax.sets


def test_terminal_typing_still_requires_confirmation(pinned: FakeReader) -> None:
    a_name_field(pinned)
    terminal = dict(FINDER, name="Terminal", bundle_id="com.apple.Terminal", path="/Terminal.app")
    pinned.records[terminal["pid"]] = terminal
    pinned.ax.front_pid = terminal["pid"]
    assert command_target.pin_window(pinned) is not None
    pinned.ax.front_pid = MUSIC["pid"]

    result = Quiet(pinned, DenyAll()).run(parse_line('type "example"'), Snapshot(app=terminal), "en")

    assert result.status == REFUSED and not pinned.sent and not pinned.ax.sets
