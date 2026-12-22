from __future__ import annotations

import pytest

from runtime import controlaction, controls
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STALE, Executor
from runtime.progress.screen import Screen
from runtime.progress.tracker import Progress
from runtime.safety import AllowAll
from runtime.session import Report

APP = {"name": "App", "bundle_id": "com.apple.Notes", "pid": 1}


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[object, str]] = []

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        self.performed.append((handle, action))
        return 0

    def AXUIElementCopyActionNames(self, handle: object, _: object) -> tuple[int, list[str]]:
        return 0, []


class FakeAX:
    def __init__(self, live: dict[str, dict[str, object]]) -> None:
        self.live = live
        self.sets: list[tuple[object, str, object]] = []
        self.AS = FakeAS()

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.live.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        self.live.setdefault(handle, {})[name] = value
        return 0


class FakeReader:
    def __init__(self, live: dict[str, dict[str, object]]) -> None:
        self.ax = FakeAX(live)

    def front(self) -> dict[str, object]:
        return dict(APP)


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, AllowAll())
        self.typed: list[str] = []
        self.keys: list[str] = []
        self.moved: list[object] = []
        self.clicks: list[tuple[float, float]] = []

    @staticmethod
    def _secure() -> bool:
        return False

    def _type_text(self, text: str) -> bool:
        self.typed.append(text)
        return True

    def _press(self, combo: str) -> bool:
        self.keys.append(combo)
        return True

    def _point_at(self, el: Element, snap: Snapshot | None = None) -> bool:
        self.moved.append(el.handle)
        return True

    def _click_verified(self, x: float, y: float) -> None:
        self.clicks.append((x, y))


def element(identifier: int, label: str, role: str, kind: str, **fields: object) -> Element:
    handle = fields.pop("handle", f"h{identifier}")
    return Element(id=identifier, role=role, kind=kind, label=label, handle=handle, **fields)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def test_read_only_flags_are_read_as_booleans_and_numbers() -> None:
    assert controls.reports_read_only(True)
    assert controls.reports_read_only(1)
    assert controls.reports_read_only("1") and controls.reports_read_only("true")
    assert not controls.reports_read_only(None)
    assert not controls.reports_read_only(False) and not controls.reports_read_only(0)
    assert not controls.reports_read_only("0") and not controls.reports_read_only("false")


@pytest.mark.parametrize("verb", ["type", "paste"])
def test_a_targeted_select_only_control_refuses_text_without_moving_or_focusing(verb: str) -> None:
    popup = element(1, "Format", "AXPopUpButton", "popup")
    reader = FakeReader({"h1": {"AXRole": "AXPopUpButton", "AXTitle": "Format"}})
    executor = RecordingExecutor(reader)
    line = 'type #1 "PDF"' if verb == "type" else "paste #1"

    result = executor.run(parse_line(line), snapshot(popup), "en")

    assert result.status == FAILED and "select-only" in result.detail
    assert reader.ax.sets == [] and executor.typed == [] and executor.keys == []
    assert executor.moved == [] and executor.clicks == []


@pytest.mark.parametrize("verb", ["type", "paste"])
def test_a_focused_select_only_control_refuses_text_without_sending_keys(verb: str) -> None:
    popup = element(1, "Actions", "AXMenuButton", "menubutton", focused=True)
    reader = FakeReader({"h1": {"AXRole": "AXMenuButton", "AXTitle": "Actions"}})
    executor = RecordingExecutor(reader)
    line = 'type "PDF"' if verb == "type" else "paste"

    result = executor.run(parse_line(line), snapshot(popup), "en")

    assert result.status == FAILED and "select-only" in result.detail
    assert reader.ax.sets == [] and executor.typed == [] and executor.keys == []


@pytest.mark.parametrize("verb", ["type", "paste"])
def test_a_numbered_control_refuses_words_and_points_to_its_arrow_keys(verb: str) -> None:
    slider = element(1, "Red", "AXSlider", "slider", value="200", value_range="0..255")
    reader = FakeReader({"h1": {"AXRole": "AXSlider", "AXTitle": "Red"}})
    executor = RecordingExecutor(reader)
    line = 'type #1 "bright"' if verb == "type" else "paste #1"

    result = executor.run(parse_line(line), snapshot(slider), "en")

    assert result.status == FAILED and "arrow keys" in result.detail
    assert reader.ax.sets == [] and executor.typed == [] and executor.keys == []


@pytest.mark.parametrize("attributes", [
    {"AXReadOnly": True},
    {"AXReadOnly": 1},
    {"AXReadOnly": "1"},
    {"AXReadOnly": "true"},
    {"AXEditable": False},
    {"AXEditable": 0},
])
def test_a_read_only_field_refuses_text_and_paste_before_focusing(attributes: dict[str, object]) -> None:
    field = element(1, "Name", "AXTextField", "textfield")
    live = {"AXRole": "AXTextField", "AXTitle": "Name", **attributes}
    reader = FakeReader({"h1": live})

    for line in ('type #1 "Name"', "paste #1"):
        executor = RecordingExecutor(reader)
        result = executor.run(parse_line(line), snapshot(field), "en")

        assert result.status == FAILED and "read-only" in result.detail
        assert reader.ax.sets == [] and executor.typed == [] and executor.keys == []
        assert executor.moved == [] and executor.clicks == []


def test_a_focused_read_only_field_refuses_text_without_sending_keys() -> None:
    field = element(1, "Name", "AXTextField", "textfield", focused=True)
    reader = FakeReader({"h1": {"AXRole": "AXTextField", "AXTitle": "Name", "AXReadOnly": True}})
    executor = RecordingExecutor(reader)

    result = executor.run(parse_line('type "Name"'), snapshot(field), "en")

    assert result.status == FAILED and "read-only" in result.detail
    assert executor.typed == [] and executor.keys == [] and reader.ax.sets == []


@pytest.mark.parametrize("enabled", [0, "0", False, "false"])
def test_a_live_disabled_field_refuses_typing_without_sending_keys(enabled: object) -> None:
    field = element(1, "Name", "AXTextField", "textfield")
    reader = FakeReader({"h1": {"AXRole": "AXTextField", "AXTitle": "Name", "AXEnabled": enabled}})
    executor = RecordingExecutor(reader)

    result = executor.run(parse_line('type #1 "Name"'), snapshot(field), "en")

    assert result.status == FAILED and "disabled" in result.detail
    assert reader.ax.sets == [] and executor.typed == [] and executor.keys == []


@pytest.mark.parametrize("enabled", [0, "0", False, "false"])
def test_a_live_disabled_button_is_not_pressed_or_touched(enabled: object) -> None:
    button = element(1, "Save", "AXButton", "button")
    reader = FakeReader({"h1": {"AXRole": "AXButton", "AXTitle": "Save", "AXEnabled": enabled}})
    executor = RecordingExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(button), "en")

    assert result.status == FAILED and "disabled" in result.detail
    assert reader.ax.AS.performed == [] and executor.moved == [] and executor.clicks == []


def test_a_combobox_that_is_not_read_only_still_accepts_typed_text() -> None:
    combobox = element(1, "Fruit", "AXComboBox", "combobox")

    assert controlaction.typing_refusal(combobox) is None
    assert controlaction.typing_refusal(combobox, {"AXReadOnly": False, "AXEditable": True}) is None


def test_a_menu_item_whose_checked_state_changed_is_stale_and_not_pressed() -> None:
    item = element(1, "View > Show Sidebar", "AXMenuItem", "menu", marked=False)
    reader = FakeReader({"h1": {"AXRole": "AXMenuItem", "AXTitle": "Show Sidebar",
                                "AXMenuItemMarkChar": "✓"}})
    executor = RecordingExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(item), "en")

    assert result.status == STALE and reader.ax.AS.performed == [] and executor.moved == []


def test_a_checked_menu_item_whose_live_check_matches_is_pressed() -> None:
    item = element(1, "View > Show Sidebar", "AXMenuItem", "menu", marked=True)
    reader = FakeReader({"h1": {"AXRole": "AXMenuItem", "AXTitle": "Show Sidebar",
                                "AXMenuItemMarkChar": "✓"}})
    executor = RecordingExecutor(reader)

    result = executor.run(parse_line("press #1"), snapshot(item), "en")

    assert result.status == DONE and reader.ax.AS.performed == [("h1", "AXPress")]


def test_a_changed_menu_check_mark_is_reported_as_menu_state_progress() -> None:
    before = Snapshot(app=dict(APP), elements=[element(1, "View > Sidebar", "AXMenuItem", "menu", marked=False)])
    after = Snapshot(app=dict(APP), elements=[element(1, "View > Sidebar", "AXMenuItem", "menu", marked=True)])

    change = Screen.read(before, None).change(Screen.read(after, None))

    assert change == "A menu item changed state. Inspect the latest controls."


def test_a_changed_choice_is_reported_as_progress_without_revealing_it() -> None:
    before = Snapshot(app=dict(APP), elements=[element(1, "Size", "AXPopUpButton", "popup", value="Small")])
    after = Snapshot(app=dict(APP), elements=[element(1, "Size", "AXPopUpButton", "popup", value="Large")])

    change = Screen.read(before, None).change(Screen.read(after, None))

    assert change == "Controls or their state changed. Inspect the latest controls."
    assert "Small" not in change and "Large" not in change


def test_a_numeric_control_change_is_progress_and_keeps_its_value_private() -> None:
    before = Snapshot(app=dict(APP), elements=[
        element(1, "Red", "AXSlider", "slider", value="200", value_range="0..255"),
    ])
    after = Snapshot(app=dict(APP), elements=[
        element(1, "Red", "AXSlider", "slider", value="201", value_range="0..255"),
    ])

    change = Screen.read(before, None).change(Screen.read(after, None))

    assert "slider" in change and "changed" in change
    assert "200" not in change and "201" not in change


def test_progress_credits_a_slider_step_as_a_real_change() -> None:
    before = Snapshot(app=dict(APP), elements=[
        element(1, "Red", "AXSlider", "slider", value="200", value_range="0..255"),
    ])
    after = Snapshot(app=dict(APP), elements=[
        element(1, "Red", "AXSlider", "slider", value="201", value_range="0..255"),
    ])
    report = Report(lang="en", transcript="Set the red slider")
    history: list[str] = []
    progress = Progress(report, history, None)

    assert progress.observe(before)
    progress.applied(Action("key", text="right", raw="key right"))
    assert progress.observe(after)

    assert report.no_effect_steps == 0
    assert history and "slider" in history[0]


def test_offscreen_web_targets_never_request_live_names_before_reveal() -> None:
    class Offscreen(FakeAX):
        def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
            """Reject attributes that could crash a browser on an offscreen target."""
            assert "AXTitle" not in names and "AXDescription" not in names

            return super().attrs(handle, names)

    reader = FakeReader({})
    reader.ax = Offscreen({"h1": {"AXRole": "AXLink", "AXEnabled": 0}})
    link = element(1, "Article", "AXLink", "link", in_web=True, offscreen=True)

    reply = RecordingExecutor(reader).run(parse_line("press #1"), snapshot(link), "en")

    assert reply.status == FAILED and "disabled" in reply.detail
