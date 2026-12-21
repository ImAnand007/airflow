from __future__ import annotations

from collections.abc import Callable

from runtime import pointrules, pointwords, surface
from runtime.actions import parse_line
from runtime.snapshot import Element, Snapshot

FRAME = [0.0, 0.0, 800.0, 600.0]
DRAG = "drag #1 100 100 200 200"
SURFACE_HANDLE = "surface"
CANNOT_COMPLETE = -25204


class HostArray:
    """An array as a host hands it over: it can be walked and counted, and it is not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through `attr`."""


class Handle:
    """A live accessibility handle as the host gives it: two refs to one element compare equal."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


class PassiveReader:
    """A reader whose hit test answers with one handle, and whose tree and actions read as a host
    hands them over: the frame decoded, the parent a handle, the actions a host array."""

    def __init__(self, hit: Handle | None, nodes: dict[str, dict],
                 actions: dict[str, list] | None = None) -> None:
        self.ax = self
        self.AS = self
        self.hit = hit
        self.nodes = nodes
        self.actions = actions

    def element_at(self, pid: int, x: float, y: float) -> Handle | None:
        return self.hit

    def attr_raw(self, handle: object, name: str) -> object:
        node = self.nodes.get(handle.name, {})
        if name == "AXParent":
            parent = node.get("AXParent")
            return Handle(parent) if isinstance(parent, str) else None
        if name == "AXChildren":
            return HostArray(node.get("AXChildren") or [])
        if name == "AXFrame":
            return HostValue() if node.get("AXFrame") is not None else None
        return None

    def attrs(self, handle: object, names: list[str]) -> dict:
        node = self.nodes.get(handle.name, {})
        values = {name: node.get(name) for name in names}
        parent = node.get("AXParent")
        values["AXParent"] = Handle(parent) if isinstance(parent, str) else None
        return values

    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, object]:
        if self.actions is None:
            raise RuntimeError("the actions could not be read")

        return 0, HostArray(self.actions.get(handle.name, []))


class FailingReader(PassiveReader):
    """A reader whose accessibility service answers the actions of an element with an error."""

    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, object]:
        return CANNOT_COMPLETE, HostArray([])


def _surface() -> Element:
    return Element(1, "AXImage", "canvas", "", frame=list(FRAME), handle=Handle(SURFACE_HANDLE), seen=True)


def _blank() -> Snapshot:
    return Snapshot(app={"pid": 7}, elements=[_surface()])


def _tree(node: dict, parent: str) -> dict[str, dict]:
    """The surface under its page and a hint element a page drew over it as a cousin under `parent`."""
    nodes = {
        SURFACE_HANDLE: {"AXRole": "AXImage", "AXFrame": list(FRAME), "AXParent": "inner"},
        "inner": {"AXRole": "AXGroup", "AXParent": "group"},
        "group": {"AXRole": "AXGroup", "AXParent": "web"},
        "web": {"AXRole": "AXWebArea", "AXParent": "window"},
        "window": {"AXRole": "AXWindow"},
    }
    nodes["hint"] = {**node, "AXFrame": list(FRAME), "AXParent": parent}
    return nodes


def _corridor(steps: int) -> dict[str, dict]:
    """A group chain that reaches the window only after `steps` steps, past the ancestor limit."""
    return {f"u{step}": {"AXRole": "AXGroup", "AXParent": "window" if step == steps else f"u{step + 1}"}
            for step in range(1, steps + 1)}


def _judge(reader: PassiveReader, line: str = DRAG) -> pointrules.Judged:
    screen = _blank()
    return pointrules.judge(parse_line(line), screen, screen.get(1), reader, read=lambda *_: pointwords.Under())


def _is_accepted(judged: pointrules.Judged) -> bool:
    return not judged.failure and judged.risk is None


def _is_refused(judged: pointrules.Judged) -> bool:
    return not judged.failure and judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_passive_group_laid_over_the_surface_is_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"), actions={"hint": []})

    assert _is_accepted(_judge(reader))


def test_a_passive_text_laid_over_the_surface_is_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXStaticText"}, "group"), actions={"hint": []})

    assert _is_accepted(_judge(reader))


def test_a_passive_picture_laid_over_the_surface_is_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXImage"}, "group"), actions={"hint": []})

    assert _is_accepted(_judge(reader))


def test_a_group_offering_a_press_over_the_surface_is_not_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"), actions={"hint": ["AXPress"]})

    assert _is_refused(_judge(reader))


def test_a_named_group_over_the_surface_is_not_the_surface() -> None:
    named = {"AXRole": "AXGroup", "AXTitle": "Delete"}
    reader = PassiveReader(Handle("hint"), _tree(named, "group"), actions={"hint": []})

    assert _is_refused(_judge(reader))


def test_a_control_role_over_the_surface_is_not_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXButton"}, "group"), actions={"hint": []})

    assert _is_refused(_judge(reader))


def test_a_passive_group_with_no_ancestor_in_common_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "u1")
    nodes.update(_corridor(8))
    reader = PassiveReader(Handle("hint"), nodes, actions={"hint": []})

    assert _is_refused(_judge(reader))


def test_a_passive_group_whose_actions_cannot_be_read_is_not_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"), actions=None)

    assert _is_refused(_judge(reader))


def test_a_passive_group_in_a_reader_with_no_action_seam_is_not_the_surface() -> None:
    reader = PassiveReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"))
    reader.AS = None

    assert _is_refused(_judge(reader))


def test_a_passive_group_whose_actions_answer_with_an_error_is_not_the_surface() -> None:
    reader = FailingReader(Handle("hint"), _tree({"AXRole": "AXGroup"}, "group"))

    assert _is_refused(_judge(reader))


def test_a_passive_group_that_does_not_hold_the_point_is_not_the_surface() -> None:
    nodes = _tree({"AXRole": "AXGroup"}, "group")
    nodes["hint"]["AXFrame"] = [400.0, 400.0, 200.0, 200.0]
    reader = PassiveReader(Handle("hint"), nodes, actions={"hint": []})

    assert _is_refused(_judge(reader))


def test_only_a_nameless_plain_role_with_no_press_like_action_is_passive() -> None:
    assert surface.is_passive("AXGroup", frozenset(), "")
    assert surface.is_passive("AXStaticText", frozenset(), "")
    assert not surface.is_passive("AXGroup", frozenset({"AXPress"}), "")
    assert not surface.is_passive("AXButton", frozenset(), "")
    assert not surface.is_passive("AXGroup", frozenset(), "Delete")


def test_shares_ancestor_walks_both_branches_to_a_common_parent_within_the_limit() -> None:
    parents = {f"n{step}": f"n{step + 1}" for step in range(20)}
    parent = _chain(parents)

    assert surface.shares_ancestor(Handle("n0"), Handle("n4"), parent)
    assert not surface.shares_ancestor(Handle("n0"), Handle("n12"), parent)


def _chain(parents: dict[str, str]) -> Callable[[object], object | None]:
    def parent(handle: object) -> object | None:
        name = parents.get(handle.name)
        return Handle(name) if name is not None else None

    return parent
