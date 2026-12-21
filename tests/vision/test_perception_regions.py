from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action, parse_line
from runtime.ground import Frame
from runtime.perception.regions import regions_for
from runtime.snapshot import Element, Snapshot


def element(number: int, frame: Frame | None = (10, 20, 100, 40)) -> Element:
    shown = list(frame) if frame is not None else None
    return Element(number, "AXButton", "button", "Control", frame=shown)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": "org.example.app"}, elements=list(elements))


def action(line: str) -> Action:
    parsed = parse_line(line)
    assert parsed is not None
    return parsed


def test_named_target_actions_map_to_the_full_element_frame() -> None:
    snap = snapshot(element(1))

    for line in ('press #1', 'focus #1', 'draw box #1', 'note #1 "here"', 'scroll #1',
                 'type #1 "hi"', 'paste #1', 'select_text #1 "hi"', 'copy #1'):
        assert regions_for(action(line), snap) == ((10.0, 20.0, 100.0, 40.0),)


def test_point_actions_center_a_48_point_region_on_the_element_point() -> None:
    snap = snapshot(element(1, frame=(100, 200, 200, 100)))

    for line in ("press #1 12 8", "open #1 12 8", "menu #1 12 8"):
        assert regions_for(action(line), snap) == ((88.0, 184.0, 48.0, 48.0),)


def test_point_actions_use_a_picture_origin_for_screen_coordinates() -> None:
    snap = snapshot(element(1, frame=(120, 120, 100, 80)))

    assert regions_for(action("press #1 30 40"), snap, origin=[100.0, 100.0, 200.0, 200.0]) == (
        (106.0, 116.0, 48.0, 48.0),
    )


def test_point_action_with_negative_screen_coordinates_is_kept() -> None:
    snap = snapshot(element(1, frame=(-200, -100, 100, 100)))

    assert regions_for(action("press #1 10 10"), snap) == ((-214.0, -114.0, 48.0, 48.0),)


def test_drag_between_named_targets_maps_both_element_frames() -> None:
    snap = snapshot(element(1, frame=(10, 10, 50, 30)), element(2, frame=(200, 100, 80, 40)))

    watched = regions_for(Action("drag", target=1, target2=2), snap)

    assert watched == ((10.0, 10.0, 50.0, 30.0), (200.0, 100.0, 80.0, 40.0))


def test_drag_between_points_maps_both_endpoint_regions() -> None:
    snap = snapshot(element(1, frame=(100, 100, 300, 200)))

    watched = regions_for(action("drag #1 10 20 110 60"), snap)

    assert watched == ((86.0, 96.0, 48.0, 48.0), (186.0, 136.0, 48.0, 48.0))


def test_drag_between_points_uses_a_picture_origin() -> None:
    snap = snapshot(element(1, frame=(50, 50, 300, 200)))

    watched = regions_for(action("drag #1 60 70 160 180"), snap, origin=[0.0, 0.0, 400.0, 400.0])

    assert watched == ((36.0, 46.0, 48.0, 48.0), (136.0, 156.0, 48.0, 48.0))


def test_offset_drag_maps_source_frame_and_destination_point_region() -> None:
    snap = snapshot(element(1, frame=(100, 100, 40, 40)))

    watched = regions_for(Action("drag", target=1, dx=120, dy=-30), snap)

    assert watched == ((100.0, 100.0, 40.0, 40.0), (216.0, 66.0, 48.0, 48.0))


def test_offset_drag_uses_the_row_grip_for_its_destination() -> None:
    snap = snapshot(replace(element(1, frame=(10, 10, 200, 30)), role="AXRow", kind="row"))

    watched = regions_for(Action("drag", target=1, dx=20, dy=10), snap)

    assert watched == ((10.0, 10.0, 200.0, 30.0), (76.0, 11.0, 48.0, 48.0))


def test_offset_drag_keeps_negative_screen_coordinates() -> None:
    snap = snapshot(element(1, frame=(-300, -200, 80, 40)))

    watched = regions_for(Action("drag", target=1, dx=-40, dy=-25), snap)

    assert watched == ((-300.0, -200.0, 80.0, 40.0), (-324.0, -229.0, 48.0, 48.0))


@pytest.mark.parametrize("line", ["key cmd+a", "paste", 'type "hi"', 'select_text "hi"', "copy", "select all"])
def test_keyboard_verbs_watch_the_focused_element_when_available(line: str) -> None:
    focused = replace(element(1, frame=(50, 60, 200, 30)), focused=True)
    snap = snapshot(element(2), focused)

    assert regions_for(action(line), snap) == ((50.0, 60.0, 200.0, 30.0),)


def test_bare_type_and_paste_watch_the_focused_text_control() -> None:
    focused_button = replace(element(1, frame=(10, 20, 100, 40)), focused=True)
    focused_field = replace(element(2, frame=(50, 60, 200, 30)), role="AXTextField",
                            kind="textfield", focused=True)
    snap = snapshot(focused_button, focused_field)

    for line in ('type "hi"', "paste"):
        assert regions_for(action(line), snap) == ((50.0, 60.0, 200.0, 30.0),)


def test_bare_type_and_paste_watch_the_only_editable_field_without_focus() -> None:
    field = replace(element(1, frame=(50, 60, 200, 30)), role="AXTextField",
                    kind="textfield", handle=object())
    snap = snapshot(field)

    for line in ('type "hi"', "paste"):
        assert regions_for(action(line), snap) == ((50.0, 60.0, 200.0, 30.0),)
    assert regions_for(action("key cmd+a"), snap) == ()


def test_keyboard_verbs_with_no_focused_element_have_no_pixel_region() -> None:
    snap = snapshot(element(1))

    assert regions_for(action("key cmd+a"), snap) == ()
    assert regions_for(action("paste"), snap) == ()


def test_copying_literal_text_does_not_watch_the_focused_element() -> None:
    focused = replace(element(1, frame=(50, 60, 200, 30)), focused=True)

    assert regions_for(action('copy "literal"'), snapshot(focused)) == ()


def test_focused_element_without_a_visual_area_has_no_pixel_region() -> None:
    offscreen = replace(element(1, frame=(50, 60, 200, 30)), focused=True, offscreen=True)
    menu = replace(element(2, frame=(50, 60, 200, 30)), focused=True, kind="menu")
    frameless = replace(element(3, frame=None), focused=True)

    assert regions_for(action("key cmd+a"), snapshot(offscreen)) == ()
    assert regions_for(action("key cmd+a"), snapshot(menu)) == ()
    assert regions_for(action("key cmd+a"), snapshot(frameless)) == ()


def test_untargeted_independent_verbs_have_no_pixel_region() -> None:
    focused = replace(element(1, frame=(50, 60, 200, 30)), focused=True)
    snap = snapshot(focused)

    for line in ('open_app "App"', 'open_url "https://example.com"', 'open_path "~/tmp"',
                 'save "~/tmp/a"', "erase", "copy_page", "back", "forward", "tab next",
                 "window left", 'answer "yes"', 'confirm "yes"', "done", "wait", "read",
                 "look", "scroll down", 'note "here"', "long"):
        assert regions_for(action(line), snap) == ()


def test_offscreen_and_menu_targets_have_no_pixel_region() -> None:
    offscreen = replace(element(1, frame=(10, 20, 100, 40)), offscreen=True)
    menu = replace(element(2, frame=None), kind="menu")
    menu_with_frame = replace(element(3, frame=(10, 20, 100, 40)), kind="menu")
    snap = snapshot(offscreen, menu, menu_with_frame)

    assert regions_for(action("press #1"), snap) == ()
    assert regions_for(action("press #2"), snap) == ()
    assert regions_for(action("press #3"), snap) == ()


def test_offscreen_and_menu_targets_still_reject_malformed_points() -> None:
    offscreen = replace(element(1), offscreen=True)
    menu = replace(element(2), kind="menu")
    snap = snapshot(offscreen, menu)

    assert regions_for(Action("press", target=1, start=("x", 10)), snap) is None
    assert regions_for(action("press #1 120 10"), snap) is None
    assert regions_for(Action("press", target=2, start=(-1, 10)), snap) is None
    assert regions_for(Action("drag", target=2, start=(10, 10), end=(150, 10)), snap) is None
    assert regions_for(action("press #1 10 10"), snap) == ()
    assert regions_for(action("press #2 10 10"), snap) == ()


def test_offscreen_and_menu_targets_still_reject_malformed_offsets() -> None:
    offscreen = replace(element(1), offscreen=True)
    menu = replace(element(2), kind="menu")
    snap = snapshot(offscreen, menu)

    assert regions_for(Action("drag", target=1, dx=float("inf"), dy=0), snap) is None
    assert regions_for(Action("drag", target=2, dx=True, dy=0), snap) is None
    assert regions_for(Action("drag", target=2, dx=10, dy=float("nan")), snap) is None
    assert regions_for(Action("drag", target=2, dx=10**400, dy=0), snap) is None
    assert regions_for(Action("drag", target=1, dx=10, dy=0), snap) == ()
    assert regions_for(Action("drag", target=2, dx=10, dy=0), snap) == ()


def test_missing_target_or_untrusted_frame_returns_none() -> None:
    snap = snapshot(element(1, frame=None), element(2, frame=(10, 10, 0, 10)),
                    element(3, frame=(float("nan"), 0, 10, 10)))

    assert regions_for(action("press #9"), snap) is None
    assert regions_for(action("press #1"), snap) is None
    assert regions_for(action("press #2"), snap) is None
    assert regions_for(action("press #3"), snap) is None


def test_malformed_target_identifiers_return_none() -> None:
    snap = snapshot(element(1))

    assert regions_for(Action("press"), snap) is None
    assert regions_for(Action("press", target=True), snap) is None
    assert regions_for(Action("key", target=1), snap) is None
    assert regions_for(Action("done", target=1), snap) is None
    assert regions_for(Action("unknown"), snap) is None


def test_malformed_or_outside_points_return_none() -> None:
    snap = snapshot(element(1, frame=(100, 100, 100, 80)))

    assert regions_for(action("press #1 120 10"), snap) is None
    assert regions_for(Action("press", target=1, start=(-1, 10)), snap) is None
    assert regions_for(Action("press", target=1, start=("x", 10)), snap) is None
    assert regions_for(action("press #1 10 10"), snap, origin=[0.0, 0.0, -1.0, 10.0]) is None
    assert regions_for(action("press #1 10 10"), snap, origin=[0.0, 0.0, 200.0, 200.0]) is None
    assert regions_for(action("drag #1 10 10 150 10"), snap) is None


def test_malformed_drag_forms_return_none() -> None:
    snap = snapshot(element(1, frame=(10, 10, 50, 30)), element(2, frame=(20, 20, 50, 30)))

    assert regions_for(Action("drag", target=1), snap) is None
    assert regions_for(Action("drag", target=1, target2=9), snap) is None
    assert regions_for(Action("drag", target=1, dx=10), snap) is None
    assert regions_for(Action("drag", target=1, start=(1, 1)), snap) is None
    assert regions_for(Action("drag", target=1, dx=10, dy=0, target2=2), snap) is None
    assert regions_for(Action("drag", target=1, dx=float("inf"), dy=0), snap) is None
    assert regions_for(Action("drag", target=1, dx=True, dy=0), snap) is None
