"""A fake accessibility backend that counts its inter-process calls, and the screens it serves.

Each `attrs` and `attr_raw` stands for one round trip to the app, as on the Mac
(`AXUIElementCopyMultipleAttributeValues` and `AXUIElementCopyAttributeValue`). The reader is the
vendored `MacReader` itself, with only its backend replaced, so a count here is the count of the
real reading code.
"""
from vendor.opendive.mac.ax import MacReader

PAGE_LINKS = 538
LINKS_PER_GROUP = 10
SHEET_BUTTONS = 8
MENU_ITEMS = 9
MENU_OWNER = "link 5"
APP = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 41}


class CountingAX:
    """Plain dicts keyed by a handle name, read the way the AX C functions are read."""

    def __init__(self, nodes: dict[str, dict], broken: frozenset[str] = frozenset(), during=None) -> None:
        self.nodes = nodes
        self.broken = broken
        self.during = during
        self.calls = 0
        self.asked: list[tuple[str, tuple]] = []

    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, element: str, name: str) -> object:
        self._ask(element, (name,))
        return self.nodes.get(element, {}).get(name)

    def attr(self, element: str, name: str) -> object:
        return self.attr_raw(element, name)

    def attrs(self, element: str, names) -> dict:
        self._ask(element, tuple(names))
        if element in self.broken:
            raise RuntimeError("the element went away")
        node = self.nodes.get(element, {})
        return {name: node.get(name) for name in names}

    def _ask(self, element: str, names: tuple) -> None:
        self.calls += 1
        self.asked.append((element, names))
        if self.during is not None:
            self.during(element)

    def calls_for(self, element: str) -> int:
        return sum(1 for asked, _ in self.asked if asked == element)

    def set_attr(self, element: str, name: str, value: object) -> int:
        self.calls += 1
        return 0

    def pid_of(self, element: str) -> int:
        return APP["pid"]


class FakeReader(MacReader):
    """The vendored reader over a counting backend, with the app in front fixed."""

    def __init__(self, ax: CountingAX) -> None:
        self.ax = ax

    def front(self) -> dict:
        return dict(APP)

    def actual_front(self) -> dict:
        return dict(APP)


def heavy_page() -> dict[str, dict]:
    """A browser window over a page of 538 links in groups of ten, and eight native controls."""
    nodes: dict[str, dict] = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "A heavy page",
                   "AXFrame": [0, 0, 1200, 800], "AXChildren": ["close", "minimize", "zoom", "toolbar", "scroll"]},
        "toolbar": {"AXRole": "AXToolbar", "AXFrame": [0, 0, 1200, 50],
                    "AXChildren": ["back", "forward", "reload", "share", "tabs"]},
        "scroll": {"AXRole": "AXScrollArea", "AXFrame": [0, 50, 1200, 750], "AXChildren": ["web"]},
        "web": {"AXRole": "AXWebArea", "AXFrame": [0, 50, 1200, 750], "AXURL": "https://example.org/",
                "AXChildren": []},
    }
    for name in ("close", "minimize", "zoom", "back", "forward", "reload", "share", "tabs"):
        nodes[name] = {"AXRole": "AXButton", "AXTitle": name, "AXFrame": [10, 10, 20, 20]}

    for index in range(PAGE_LINKS):
        group = f"group {index // LINKS_PER_GROUP}"
        if group not in nodes:
            nodes[group] = {"AXRole": "AXGroup", "AXFrame": [0, 60, 1200, 700], "AXChildren": []}
            nodes["web"]["AXChildren"].append(group)
        link = f"link {index}"
        nodes[group]["AXChildren"].append(link)
        nodes[link] = {"AXRole": "AXLink", "AXTitle": f"Result {index}", "AXFrame": [20, 60 + index % 700, 300, 18],
                       "AXURL": f"https://example.org/{index}"}
    return nodes


def with_sheet(nodes: dict[str, dict], role: str = "AXSheet", subrole: str = "", parent: str = "window") -> dict[str, dict]:
    """The page with a surface of twelve controls attached to its window (or to `parent`)."""
    nodes[parent]["AXChildren"].append("sheet")
    nodes["sheet"] = {"AXRole": role, "AXSubrole": subrole, "AXFrame": [300, 50, 600, 400],
                      "AXChildren": ["name", "where", "hide extension", "format", "sheet group"]}
    nodes["name"] = {"AXRole": "AXTextField", "AXTitle": "Save As", "AXFrame": [320, 70, 300, 22]}
    nodes["where"] = {"AXRole": "AXTextField", "AXTitle": "Tags", "AXFrame": [320, 100, 300, 22]}
    nodes["hide extension"] = {"AXRole": "AXCheckBox", "AXTitle": "Hide extension", "AXFrame": [320, 130, 200, 22]}
    nodes["format"] = {"AXRole": "AXPopUpButton", "AXTitle": "Format", "AXFrame": [320, 160, 200, 22]}
    nodes["sheet group"] = {"AXRole": "AXGroup", "AXFrame": [300, 300, 600, 100], "AXChildren": []}
    for index in range(SHEET_BUTTONS):
        button = f"sheet button {index}"
        nodes["sheet group"]["AXChildren"].append(button)
        nodes[button] = {"AXRole": "AXButton", "AXTitle": f"Choice {index}", "AXFrame": [320 + index * 60, 360, 50, 22]}
    return nodes


def with_context_menu(nodes: dict[str, dict]) -> dict[str, dict]:
    """The page with the menu of one of its links open: nine items."""
    nodes[MENU_OWNER]["AXChildren"] = ["context menu"]
    nodes["context menu"] = {"AXRole": "AXMenu", "AXChildren": []}
    for index in range(MENU_ITEMS):
        item = f"menu item {index}"
        nodes["context menu"]["AXChildren"].append(item)
        nodes[item] = {"AXRole": "AXMenuItem", "AXTitle": f"Action {index}", "AXEnabled": True}
    return nodes


def with_alert_in_front(nodes: dict[str, dict]) -> dict[str, dict]:
    """The app's focused window is an alert of its own, in front of the page's window."""
    nodes["app"]["AXFocusedWindow"] = "alert"
    nodes["alert"] = {"AXRole": "AXWindow", "AXSubrole": "AXDialog", "AXTitle": "", "AXFrame": [400, 200, 400, 200],
                      "AXChildren": ["don't save", "cancel", "save"]}
    for name in ("don't save", "cancel", "save"):
        nodes[name] = {"AXRole": "AXButton", "AXTitle": name, "AXFrame": [420, 350, 80, 22]}
    return nodes


def with_menu_bar(nodes: dict[str, dict]) -> dict[str, dict]:
    """A menu bar of one menu with one item: File > New Window, cmd+n."""
    nodes["app"]["AXMenuBar"] = "menu bar"
    nodes["menu bar"] = {"AXRole": "AXMenuBar", "AXChildren": ["file"]}
    nodes["file"] = {"AXRole": "AXMenuBarItem", "AXTitle": "File", "AXChildren": ["file menu"]}
    nodes["file menu"] = {"AXRole": "AXMenu", "AXChildren": ["new window"]}
    nodes["new window"] = {"AXRole": "AXMenuItem", "AXTitle": "New Window", "AXEnabled": True, "AXMenuItemCmdChar": "N",
                           "AXMenuItemCmdModifiers": 0}
    return nodes
