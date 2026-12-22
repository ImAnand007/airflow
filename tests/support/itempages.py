from __future__ import annotations

from itertools import count

from runtime.axtree import capture
from runtime.snapshot import Projection, Snapshot
from tests.support.axfakes import CountingAX, FakeReader

PLANNER = Projection(values=True)
WINDOW = [100, 50, 1200, 800]
LINE_HEIGHT = 14


def node(role: str, name: str = "", *children: dict, frame: list[float] | None = None, **attributes: object) -> dict:
    """One node of a page: its name is what it says, for a text, and its title for anything else."""
    says = {"AXValue" if role == "AXStaticText" else "AXTitle": name} if name else {}

    return {"AXRole": role, "AXFrame": frame, **says, **attributes, "children": children}


def text(says: str, **attributes: object) -> dict:
    return node("AXStaticText", says, **attributes)


def button(name: str = "", **attributes: object) -> dict:
    return node("AXButton", name, **attributes)


def group(*children: dict, **attributes: object) -> dict:
    return node("AXGroup", "", *children, **attributes)


def page(*children: dict) -> Snapshot:
    """What is read of a window with a page that holds these nodes, each in a line of its own when it says no frame."""
    nodes: dict[str, dict] = {"app": {"AXFocusedWindow": "window", "AXMenuBar": None}}
    numbers, lines = count(), count()

    def add(handle: str, one: dict) -> str:
        line = next(lines)
        one["AXFrame"] = one["AXFrame"] or [200, WINDOW[1] + LINE_HEIGHT * line, 300, LINE_HEIGHT - 2]
        inside = [add(f"node {next(numbers)}", child) for child in one["children"]]
        nodes[handle] = {**{key: value for key, value in one.items() if key != "children"}, "AXChildren": inside}

        return handle

    web = node("AXWebArea", "", *children, frame=WINDOW, AXURL="https://example.org/")
    add("window", node("AXWindow", "Page", web, frame=WINDOW))

    return capture(FakeReader(CountingAX(nodes)), menus=False)


def controls(snapshot: Snapshot, projection: Projection = PLANNER) -> list[str]:
    """The lines of the controls a planner reads, without their numbers."""
    return [line.partition(" ")[2] for line in snapshot.render(projection).splitlines() if line.startswith("#")]
