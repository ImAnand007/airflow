"""What a round with a picture of a surface leaves out of the element list.

The picture is of a surface the planner acts on by points, so an element inside it that has no
name of its own is shown by the picture already. Named controls, fields, the surface itself and
everything outside the picture stay. Fakes only (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

from runtime.axtree import Element, Snapshot
from runtime.planner import screen_text, user_message
from runtime.snapshot import Projection

SURFACE_FRAME = (0.0, 0.0, 800.0, 600.0)


def surface(*, in_web: bool = True) -> Element:
    return Element(id=1, role="AXImage", kind="canvas", label="drawing surface 800 wide 600 high",
                   frame=[0.0, 0.0, 800.0, 600.0], in_web=in_web)


def board() -> Snapshot:
    return Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari"}, window="Board",
                    elements=[
                        surface(),
                        Element(2, "AXGroup", "group", "", frame=[10.0, 10.0, 100.0, 40.0], in_web=True),
                        Element(3, "AXButton", "button", "Undo", frame=[700.0, 10.0, 60.0, 30.0], in_web=True),
                        Element(4, "AXTextField", "textfield", "", frame=[100.0, 500.0, 200.0, 30.0]),
                        Element(5, "AXImage", "icon", "Seven", frame=[50.0, 50.0, 40.0, 40.0],
                                in_web=True, child_derived=True),
                        Element(6, "AXStaticText", "link", "Score", frame=[400.0, 400.0, 80.0, 20.0],
                                in_web=True, seen=True),
                        Element(7, "AXButton", "button", "Outside", frame=[10.0, 700.0, 60.0, 30.0]),
                    ])


def lines(snap: Snapshot, pictured: tuple[float, ...] | None) -> list[str]:
    projection = Projection(private=False, values=True, pictured=pictured).for_snapshot(snap)
    return list(snap.lines(projection))


def ids(text: str) -> list[int]:
    return [int(line.split()[0][1:]) for line in text.splitlines() if line.startswith("#")]


def test_without_a_picture_every_element_is_in_the_list() -> None:
    assert ids(screen_text(board(), private=False, values=True)) == [1, 2, 3, 4, 5, 6, 7]


def test_a_picture_of_the_surface_leaves_out_what_it_shows_without_a_name() -> None:
    text = screen_text(board(), private=False, values=True, pictured=SURFACE_FRAME)

    assert ids(text) == [1, 3, 4, 7]


def test_the_surface_itself_keeps_its_line() -> None:
    text = screen_text(board(), private=False, values=True, pictured=SURFACE_FRAME)

    assert '#1 canvas "drawing surface 800 wide 600 high"' in text


def test_a_named_control_inside_the_surface_keeps_its_line() -> None:
    text = screen_text(board(), private=False, values=True, pictured=SURFACE_FRAME)

    assert '#3 button "Undo"' in text


def test_a_field_inside_the_surface_keeps_its_line_even_with_no_label() -> None:
    text = screen_text(board(), private=False, values=True, pictured=SURFACE_FRAME)

    assert '#4 textfield ""' in text


def test_everything_outside_the_picture_keeps_its_line() -> None:
    text = screen_text(board(), private=False, values=True, pictured=SURFACE_FRAME)

    assert '#7 button "Outside"' in text


def test_a_whole_window_picture_is_given_no_frame_to_leave_out() -> None:
    whole = Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder"}, window="Home",
                     elements=[Element(2, "AXGroup", "group", "", frame=[10.0, 10.0, 100.0, 40.0])])

    assert ids(screen_text(whole, private=False, values=True, pictured=None)) == [2]


def test_user_message_carries_the_same_projection() -> None:
    text = user_message("en", "draw", board(), [], private=False, values=True, pictured=SURFACE_FRAME)

    assert "#2 group" not in text and "#5 icon" not in text and "#6 link" not in text
    assert '#3 button "Undo"' in text


def test_a_picture_of_a_surface_keeps_the_menus_out_of_the_count() -> None:
    snap = board()
    snap.elements.append(Element(8, "AXMenuItem", "menu", "File > Save", shortcut="cmd+s"))

    projection = Projection(private=False, values=True, pictured=SURFACE_FRAME).for_snapshot(snap)

    assert projection.left_out_by_picture(snap.elements) == 3
