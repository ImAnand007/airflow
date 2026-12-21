from __future__ import annotations

from runtime.axtree import Element, Snapshot


class HostArray:
    """Children as a host hands them over: they can be walked and counted, and are not a list."""

    def __init__(self, items: list) -> None:
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through `attr`."""


class FakeAS:
    """The two accessibility calls the executor makes itself."""

    def __init__(self, ax: FakeAX) -> None:
        self.ax = ax
        self.performed: list = []
        self.on_action: dict = {}

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.ax.nodes.get(handle, {}).get("actions", ()))

    def AXUIElementPerformAction(self, handle, name):
        self.performed.append((handle, name))
        hook = self.on_action.get((handle, name))
        if hook is not None:
            hook()

        return 0


class FakeAX:
    """An accessibility backend over a dictionary tree, handing values over the way a host does."""

    def __init__(self, nodes: dict) -> None:
        self.nodes = nodes
        self.AS = FakeAS(self)
        self.hit: str | None = None

    def attr_raw(self, handle, name):
        value = self.nodes.get(handle, {}).get(name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()

        return value

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})

        return {name: node[name] for name in names if name in node}

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        return self.hit


class FakeReader:
    def __init__(self, nodes: dict) -> None:
        self.ax = FakeAX(nodes)

    def front(self) -> dict:
        return {"name": "App", "bundle_id": "com.example.app", "pid": 7}


class Hands:
    """The pointer and the keyboard, recorded instead of sent to this machine."""

    def __init__(self) -> None:
        self.clicks: list = []
        self.presses: list = []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04) -> bool:
        self.clicks.append((x, y, button))

        return True

    def press(self, combo, should_stop=None) -> bool:
        self.presses.append(combo)

        return True

    def glide_to(self, x, y, ms=180, should_stop=None) -> bool:
        return True


def snap(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": "com.example.app", "pid": 7}, elements=list(elements))


def item(title: str, **attributes) -> dict:
    return {"AXRole": "AXMenuItem", "AXTitle": title, **attributes}


def menu_under(nodes: dict, owner: str, titles: list[str]) -> None:
    """A menu of `titles` hanging from `owner`, the way an app shows it."""
    items = [f"i{index}" for index in range(len(titles))]
    nodes[owner] = {**nodes.get(owner, {}), "AXChildren": ["m"]}
    nodes["m"] = {"AXRole": "AXMenu", "AXChildren": items}
    for handle, title in zip(items, titles):
        nodes[handle] = item(title)


def row(nodes: dict) -> Element:
    """A row of a list inside a window, as the snapshot hands it over."""
    nodes.update({"row": {"AXRole": "AXRow", "AXTitle": "informe.txt", "AXParent": "win"},
                  "win": {"AXRole": "AXWindow"}})

    return Element(id=1, role="AXRow", kind="row", label="informe.txt",
                   frame=[100.0, 100.0, 300.0, 20.0], handle="row")


def button(nodes: dict) -> Element:
    """A button inside a window, with no menu action of its own."""
    nodes.update({"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXParent": "win", "actions": ()},
                  "win": {"AXRole": "AXWindow"}})

    return Element(id=1, role="AXButton", kind="button", label="Archivo",
                   frame=[100.0, 100.0, 40.0, 20.0], handle="b")
