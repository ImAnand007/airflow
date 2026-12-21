from __future__ import annotations

from collections.abc import Callable

from runtime import pointrules, pointwords, surface
from runtime.actions import parse_line
from runtime.snapshot import Element, Snapshot

FRAME = [0.0, 0.0, 800.0, 600.0]
# A surface narrow enough that a picture under the size a surface has can still cover it.
NARROW_FRAME = [0.0, 0.0, 520.0, 340.0]
NARROW_PICTURE = [0.0, 0.0, 479.0, 340.0]
DRAG = "drag #1 100 100 200 200"
SURFACE_HANDLE = "surface"


class HostArray:
    """An array as a host hands it over: it can be walked and counted, and it is not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class Handle:
    """A live accessibility handle as the host gives it: two refs to one element compare equal."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


class PassiveReader:
    """A reader whose hit test answers with one handle, and whose tree reads as a host hands it
    over: the parent a handle, the frame decoded, the children a host array. The action seam is
    present and counts its reads, so a test can show that nothing judges a layer by its actions."""

    def __init__(self, hit: Handle | None, nodes: dict[str, dict],
                 actions: dict[str, list] | None = None) -> None:
        self.ax = self
        self.AS = self
        self.hit = hit
        self.nodes = nodes
        self.actions = actions
        self.action_reads = 0

    def element_at(self, pid: int, x: float, y: float) -> Handle | None:
        return self.hit

    def attr_raw(self, handle: object, name: str) -> object:
        if name != "AXParent":
            return None
        parent = self.nodes.get(handle.name, {}).get("AXParent")

        return Handle(parent) if isinstance(parent, str) else None

    def attrs(self, handle: object, names: list[str]) -> dict:
        node = self.nodes.get(handle.name, {})
        values = {name: node.get(name) for name in names}
        parent = node.get("AXParent")
        values["AXParent"] = Handle(parent) if isinstance(parent, str) else None
        return values

    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, object]:
        self.action_reads += 1
        return 0, HostArray((self.actions or {}).get(handle.name, []))


def _surface(frame: list | None = None, seen: bool = True) -> Element:
    return Element(1, "AXImage", "canvas", "", frame=list(frame or FRAME), handle=Handle(SURFACE_HANDLE), seen=seen)


def _blank(frame: list | None = None, seen: bool = True) -> Snapshot:
    return Snapshot(app={"pid": 7}, elements=[_surface(frame, seen)])


def _tree(node: dict, parent: str, frame: list | None = None) -> dict[str, dict]:
    """The surface under its page and content a page drew over it as a cousin under `parent`."""
    surface_frame = list(frame or FRAME)
    nodes = {
        SURFACE_HANDLE: {"AXRole": "AXImage", "AXFrame": surface_frame, "AXParent": "inner"},
        "inner": {"AXRole": "AXGroup", "AXParent": "group"},
        "group": {"AXRole": "AXGroup", "AXParent": "web"},
        "web": {"AXRole": "AXWebArea", "AXParent": "window"},
        "window": {"AXRole": "AXWindow"},
    }
    nodes["hint"] = {**node, "AXFrame": list(node.get("AXFrame") or surface_frame), "AXParent": parent}
    return nodes


def _corridor(steps: int) -> dict[str, dict]:
    """A group chain that reaches the window only after `steps` steps, past the ancestor limit."""
    return {f"u{step}": {"AXRole": "AXGroup", "AXParent": "window" if step == steps else f"u{step + 1}"}
            for step in range(1, steps + 1)}


def _judge(reader: PassiveReader, line: str = DRAG, seen: bool = True,
           frame: list | None = None) -> pointrules.Judged:
    screen = _blank(frame, seen)
    return pointrules.judge(parse_line(line), screen, screen.get(1), reader, read=lambda *_: pointwords.Under())


def _is_accepted(judged: pointrules.Judged) -> bool:
    return not judged.failure and judged.risk is None


def _is_refused(judged: pointrules.Judged) -> bool:
    return not judged.failure and judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_full_cover_nameless_group_is_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"))

    assert _is_accepted(_judge(reader))


def test_a_full_cover_nameless_text_is_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXStaticText"}, "group"))

    assert _is_accepted(_judge(reader))


def test_a_nameless_picture_laid_over_the_surface_is_the_surface() -> None:
    """The picture is under the size a surface has, so only the layer rule can accept it."""
    nodes = _tree({"AXRole": "AXImage", "AXFrame": list(NARROW_PICTURE)}, "group", frame=NARROW_FRAME)
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_accepted(_judge(reader, frame=NARROW_FRAME))


def test_a_full_cover_group_that_advertises_a_press_is_still_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"),
                           actions={"hint": ["AXPress", "AXShowMenu"]})

    assert _is_accepted(_judge(reader))
    assert reader.action_reads == 0


def test_a_layer_over_the_surface_is_not_the_surface_for_a_click() -> None:
    """Only a drag crosses plain content over a surface: a click keeps the refusal."""
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"))

    assert _is_refused(_judge(reader, "press #1 100 100", seen=False))


def test_a_nameless_group_smaller_than_the_surface_is_not_the_surface() -> None:
    """A layer that does not cover the surface could take the gesture itself, so it is refused."""
    nodes = _tree({"AXRole": "AXGroup"}, "group")
    nodes["hint"]["AXFrame"] = [0.0, 0.0, 400.0, 300.0]
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_named_full_cover_group_is_not_the_surface() -> None:
    named = {"AXRole": "AXGroup", "AXTitle": "Toolbar"}
    reader = PassiveReader(Handle("hint"), _tree(named, "group"))

    assert _is_refused(_judge(reader))


def test_a_layer_that_holds_readable_text_is_not_the_surface() -> None:
    text = {"AXRole": "AXStaticText", "AXValue": "Delete"}
    reader = PassiveReader(Handle("hint"), _tree(text, "group"))

    assert _is_refused(_judge(reader))


def test_a_button_over_the_surface_is_not_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXButton"}, "group"))

    assert _is_refused(_judge(reader))


def test_a_full_cover_layer_with_no_ancestor_in_common_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "u1")
    nodes.update(_corridor(8))
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_layer_inside_a_control_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXStaticText"}, "button")
    nodes["button"] = {"AXRole": "AXButton", "AXParent": "group"}
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_layer_under_a_named_container_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "panel")
    nodes["panel"] = {"AXRole": "AXGroup", "AXTitle": "Toolbar", "AXParent": "group"}
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_layer_that_shares_only_the_window_with_the_surface_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "chrome")
    nodes["chrome"] = {"AXRole": "AXGroup", "AXParent": "window"}
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_layer_drawn_on_another_page_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "other")
    nodes["other"] = {"AXRole": "AXGroup", "AXParent": "other page"}
    nodes["other page"] = {"AXRole": "AXWebArea", "AXParent": "window"}
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_a_layer_that_does_not_hold_the_point_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "group")
    nodes["hint"]["AXFrame"] = [400.0, 400.0, 200.0, 200.0]
    reader = PassiveReader(Handle("hint"), nodes)

    assert _is_refused(_judge(reader))


def test_only_a_nameless_plain_role_is_passive() -> None:
    assert surface.is_passive("AXGroup", "")
    assert surface.is_passive("AXStaticText", "")
    assert surface.is_passive("AXImage", "")
    assert not surface.is_passive("AXButton", "")
    assert not surface.is_passive("AXGroup", "Delete")


def test_ancestors_of_lists_the_element_and_what_it_is_inside_up_to_the_limit() -> None:
    parents = {f"n{step}": f"n{step + 1}" for step in range(20)}
    parent = _chain(parents)

    found = surface.ancestors_of(Handle("n0"), parent)

    assert len(found) == surface.MAX_ANCESTORS
    assert Handle("n0") in found
    assert Handle("n7") in found
    assert Handle("n8") not in found


def _chain(parents: dict[str, str]) -> Callable[[object], object | None]:
    def parent(handle: object) -> object | None:
        name = parents.get(handle.name)
        return Handle(name) if name is not None else None

    return parent
