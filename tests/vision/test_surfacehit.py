from __future__ import annotations

from collections.abc import Callable

from runtime import pointrules, pointwords, surface
from runtime.actions import parse_line
from runtime.snapshot import Element, Snapshot

FRAME = [0.0, 0.0, 800.0, 600.0]
DRAG = "drag #1 100 100 200 200"


class Handle:
    """A live accessibility handle as the host gives it: two refs to one element compare equal."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


class HitReader:
    """A reader whose hit test answers with one handle and whose tree names every parent."""

    def __init__(self, hit: Handle | None, parents: dict[str, str]) -> None:
        self.ax = self
        self.hit = hit
        self.parents = parents

    def element_at(self, pid: int, x: float, y: float) -> Handle | None:
        return self.hit

    def attr_raw(self, handle: object, name: str) -> object:
        if name != "AXParent":
            return None
        parent = self.parents.get(handle.name)

        return Handle(parent) if parent is not None else None


def _surface(handle: str = "surface") -> Element:
    return Element(1, "AXImage", "canvas", "", frame=list(FRAME), handle=Handle(handle), seen=True)


def _judge(reader: HitReader, snapshot: Snapshot, line: str = DRAG) -> pointrules.Judged:
    return pointrules.judge(parse_line(line), snapshot, snapshot.get(1), reader, read=lambda *_: pointwords.Under())


def _blank() -> Snapshot:
    return Snapshot(app={"pid": 7}, elements=[_surface()])


def test_the_surface_itself_is_the_hit() -> None:
    judged = _judge(HitReader(Handle("surface"), {}), _blank())

    assert not judged.failure and judged.risk is None


def test_a_hit_inside_the_surface_is_the_surface() -> None:
    judged = _judge(HitReader(Handle("shape"), {"shape": "group", "group": "surface"}), _blank())

    assert not judged.failure and judged.risk is None


def test_a_hit_wrapping_the_surface_is_the_surface() -> None:
    judged = _judge(HitReader(Handle("wrapper"), {"surface": "wrapper"}), _blank())

    assert not judged.failure and judged.risk is None


def test_a_hit_on_another_control_is_not_the_surface() -> None:
    judged = _judge(HitReader(Handle("button"), {"button": "page", "page": "window"}), _blank())

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_hit_beyond_the_walk_is_not_the_surface() -> None:
    parents = {f"g{step}": f"g{step + 1}" for step in range(1, 20)}
    parents["surface"] = "g1"

    judged = _judge(HitReader(Handle("g9"), parents), _blank())

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_missing_hit_keeps_the_refusal() -> None:
    judged = _judge(HitReader(None, {}), _blank())

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_named_control_over_the_surface_is_judged_by_that_name() -> None:
    button = Element(2, "AXButton", "button", "Delete", frame=[80.0, 80.0, 60.0, 40.0], handle=Handle("button"))
    snapshot = Snapshot(app={"pid": 7}, elements=[_surface(), button])

    judged = _judge(HitReader(Handle("button"), {"button": "page"}), snapshot, "press #1 100 100")

    assert judged.risk is not None and judged.risk.what == "Delete"


def test_the_walk_stops_after_the_named_number_of_ancestors() -> None:
    chain = {f"n{step}": f"n{step + 1}" for step in range(20)}
    parent = _chain(chain)

    assert surface.reaches(Handle("n0"), Handle("n7"), parent)
    assert not surface.reaches(Handle("n0"), Handle("n8"), parent)


def test_holds_accepts_a_child_and_a_wrapper_and_refuses_an_unrelated_control() -> None:
    parent = _chain({"child": "surface", "surface": "wrapper", "wrapper": "page"})

    assert surface.holds(Handle("child"), Handle("surface"), parent)
    assert surface.holds(Handle("wrapper"), Handle("surface"), parent)
    assert not surface.holds(Handle("button"), Handle("surface"), parent)


def _chain(parents: dict[str, str]) -> Callable[[object], object | None]:
    def parent(handle: object) -> object | None:
        next_name = parents.get(handle.name)
        return Handle(next_name) if next_name is not None else None

    return parent
