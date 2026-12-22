from dataclasses import replace

import pytest

from runtime.actions import Action, parse
from runtime.binding import Binding
from runtime.realtime.freshness import is_current_target
from runtime.snapshot import Element, Snapshot

APP = {"name": "Editor", "bundle_id": "com.example.Editor", "pid": 42}
WINDOW = Binding("editor-window")
URL = "https://example.test/doc"


def snapshot(elements: list[Element] | None = None, *, binding: Binding | None = WINDOW,
             **fields: object) -> Snapshot:
    return Snapshot(app=dict(APP), window="Draft.txt",
                    elements=list(elements if elements is not None else [button()]),
                    binding=binding, **fields)


def button(label: str = "Save", *, identifier: int = 1, handle: str | None = "save",
           frame: list[float] | None = None, **fields: object) -> Element:
    return Element(identifier, "AXButton", "button", label, handle=handle, frame=frame, **fields)


def press(identifier: int = 1) -> Action:
    return parse(f"press #{identifier}")[0]


def test_the_same_target_on_an_unchanged_read_is_current() -> None:
    assert is_current_target(press(), snapshot(), snapshot())


@pytest.mark.parametrize("binding", [Binding("other-window"), Binding("editor-window", (0,), "doc-2", URL),
                                     Binding("editor-window", (0,), "doc-1", "https://example.test/other")])
def test_a_changed_window_or_document_binding_is_not_current(binding: Binding) -> None:
    assert not is_current_target(press(), snapshot(binding=Binding("editor-window", (0,), "doc-1", URL)),
                                 snapshot(binding=binding))


@pytest.mark.parametrize("fields", [
    {"window": "Other.txt"},
    {"dialog": "sheet", "scope": "sheet"},
    {"context_menu": True, "scope": "context menu"},
])
def test_a_changed_window_modal_or_menu_context_is_not_current(fields: dict[str, object]) -> None:
    fresh = snapshot()
    for name, value in fields.items():
        setattr(fresh, name, value)

    assert not is_current_target(press(), snapshot(), fresh)


@pytest.mark.parametrize("stats", [{"error": "no front app"}, {"window": {"error": "cannot complete"}},
                                     {"menu": {"error": "unreadable"}}])
def test_a_read_error_is_not_current(stats: dict[str, object]) -> None:
    assert not is_current_target(press(), snapshot(), snapshot(stats=stats))
    assert not is_current_target(press(), snapshot(stats=stats), snapshot())


def windowless(error: str) -> Snapshot:
    item = Element(1, "AXMenuItem", "menu", "File > New Window", handle="new")
    return Snapshot(app=dict(APP), elements=[item], stats={"window": {"nodes": 0, "error": error}})


@pytest.mark.parametrize("line", ["press #1", "key cmd+n"])
def test_an_app_with_no_window_still_takes_its_menus_and_its_keys(line: str) -> None:
    screen = windowless("no window: -25212 no value")

    assert is_current_target(parse(line)[0], screen, screen)


def test_an_app_that_did_not_answer_for_its_window_is_not_current() -> None:
    screen = windowless("no window: -25204 cannot complete")

    assert not is_current_target(press(), screen, screen)


@pytest.mark.parametrize("app", [
    {"bundle_id": "com.example.Editor"},
    {"pid": 42},
    {"pid": 0, "bundle_id": "com.example.Editor"},
    {"pid": True, "bundle_id": "com.example.Editor"},
    {"pid": 42, "bundle_id": ""},
])
def test_a_snapshot_without_valid_app_identity_is_not_current(app: dict[str, object]) -> None:
    invalid = Snapshot(app=dict(app), window="Draft.txt", elements=[button()], binding=WINDOW)

    assert not is_current_target(press(), invalid, invalid)


def test_a_reused_id_with_a_new_handle_is_not_current() -> None:
    assert not is_current_target(press(), snapshot(), snapshot([button(handle="replacement")]))


@pytest.mark.parametrize("change", [
    {"label": "Delete"},
    {"enabled": False},
    {"secure": True},
    {"href": "https://example.test/other"},
])
def test_a_changed_target_control_state_is_not_current(change: dict[str, object]) -> None:
    assert not is_current_target(press(), snapshot(), snapshot([button(**change)]))


def test_a_target_that_moved_on_screen_is_not_current() -> None:
    planned = snapshot([button(frame=[10.0, 10.0, 80.0, 24.0])])
    fresh = snapshot([button(frame=[10.0, 60.0, 80.0, 24.0])])

    assert not is_current_target(press(), planned, fresh)


def test_a_handleless_target_is_current_only_at_the_same_frame() -> None:
    planned = snapshot([button(handle=None, frame=[10.0, 10.0, 80.0, 24.0])])
    same = snapshot([button(handle=None, frame=[10.0, 10.0, 80.0, 24.0])])
    moved = snapshot([button(handle=None, frame=[10.0, 30.0, 80.0, 24.0])])

    assert is_current_target(press(), planned, same)
    assert not is_current_target(press(), planned, moved)


def test_a_target_without_a_handle_or_frame_is_not_current() -> None:
    assert not is_current_target(press(), snapshot([button(handle=None)]), snapshot([button(handle=None)]))


def test_a_handleless_target_with_an_unusable_frame_is_not_current() -> None:
    empty_frame = [0.0, 0.0, 0.0, 0.0]

    assert not is_current_target(press(), snapshot([button(handle=None, frame=empty_frame)]),
                                 snapshot([button(handle=None, frame=empty_frame)]))


def test_a_handle_present_on_only_one_read_is_not_current() -> None:
    planned = snapshot([button(handle="save")])
    fresh = snapshot([button(handle=None, frame=[10.0, 10.0, 80.0, 24.0])])

    assert not is_current_target(press(), planned, fresh)


def test_a_target_missing_from_the_fresh_read_is_not_current() -> None:
    fresh = snapshot([button(identifier=2, label="Cancel", handle="cancel")])

    assert not is_current_target(press(1), snapshot(), fresh)


def test_a_replaced_selection_is_not_current() -> None:
    row = Element(1, "AXRow", "row", "Item", selected=True, handle="row-1")
    save = button(identifier=2)

    assert not is_current_target(press(2), snapshot([row, save]),
                                 snapshot([replace(row, handle="row-2"), save]))


def test_a_pressed_control_that_changed_selection_state_is_not_current() -> None:
    before = snapshot([button(selected=False)])
    after = snapshot([button(selected=True)])

    assert not is_current_target(press(), before, after)


def test_changed_focus_is_not_current_for_key_and_paste() -> None:
    field = Element(1, "AXTextField", "textfield", "Body", focused=True, handle="body")
    other = Element(2, "AXTextField", "textfield", "Title", handle="title")
    planned = snapshot([field, other])
    unfocused = snapshot([replace(field, focused=False), other])

    assert not is_current_target(Action("key", text="cmd+a"), planned, unfocused)
    assert not is_current_target(Action("paste"), planned, unfocused)


def test_unchanged_focus_is_current_for_key_and_paste() -> None:
    field = Element(1, "AXTextField", "textfield", "Body", focused=True, handle="body")
    planned = snapshot([field])

    assert is_current_target(Action("key", text="cmd+a"), planned, snapshot([field]))
    assert is_current_target(Action("paste"), planned, snapshot([field]))


def test_unrelated_focus_and_content_changes_do_not_invalidate_a_named_target() -> None:
    field = Element(2, "AXTextField", "textfield", "Body", focused=True, handle="body")
    planned = snapshot([button(), field], texts=["old text"])
    fresh = snapshot([button(), replace(field, focused=False, label="Changed")], texts=["new text"])

    assert is_current_target(press(), planned, fresh)


def test_drag_checks_both_endpoints() -> None:
    source = Element(1, "AXRow", "row", "File", handle="file")
    destination = button(identifier=2, label="Trash", handle="trash", frame=[100.0, 100.0, 60.0, 60.0])
    planned = snapshot([source, destination])
    action = parse("drag #1 #2")[0]

    assert is_current_target(action, planned, snapshot([source, destination]))
    assert not is_current_target(action, planned, snapshot([source, replace(destination, handle="other")]))
    assert not is_current_target(action, planned,
                                 snapshot([source, replace(destination, frame=[200.0, 100.0, 60.0, 60.0])]))
    assert not is_current_target(action, planned, snapshot([replace(source, enabled=False), destination]))


def test_a_point_action_keeps_its_target_identity_and_frame() -> None:
    canvas = Element(1, "AXImage", "canvas", "", handle="board", frame=[0.0, 0.0, 500.0, 400.0])
    planned = snapshot([canvas])
    action = parse("press #1 10 20")[0]

    assert is_current_target(action, planned, snapshot([canvas]))
    assert is_current_target(parse("drag #1 10 20 30 40")[0], planned, snapshot([canvas]))
    assert not is_current_target(action, planned, snapshot([replace(canvas, handle="other")]))
    assert not is_current_target(action, planned, snapshot([replace(canvas, frame=[0.0, 0.0, 600.0, 400.0])]))


def test_a_point_action_without_a_usable_frame_is_not_current() -> None:
    canvas = Element(1, "AXImage", "canvas", "", handle="board", frame=None)
    action = parse("press #1 10 20")[0]

    assert not is_current_target(action, snapshot([canvas]), snapshot([canvas]))


def test_same_unbound_object_is_current_when_valid() -> None:
    planned = snapshot(binding=None)

    assert is_current_target(press(), planned, planned)


def test_unbound_snapshots_need_matching_live_handles_as_strong_proof() -> None:
    planned = snapshot(binding=None)
    handleless = button(handle=None, frame=[10.0, 10.0, 80.0, 24.0])

    assert is_current_target(press(), planned, snapshot(binding=None))
    assert not is_current_target(press(), snapshot([handleless], binding=None),
                                 snapshot([button(handle=None, frame=[10.0, 10.0, 80.0, 24.0])], binding=None))


def test_a_same_object_with_a_read_error_is_not_current() -> None:
    invalid = snapshot(binding=None, stats={"error": "no front app"})

    assert not is_current_target(press(), invalid, invalid)


def test_a_snapshot_bound_on_only_one_read_is_not_current() -> None:
    assert not is_current_target(press(), snapshot(), snapshot(binding=None))
    assert not is_current_target(press(), snapshot(binding=None), snapshot())
