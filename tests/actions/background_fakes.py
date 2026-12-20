from runtime.background import Ports, Request
from runtime.capabilities import BackgroundOperation
from runtime.target import Target

NOTES = Target(pid=41, bundle_id="com.apple.Notes", path="/Applications/Notes.app",
               name="Notes", window="win")
PRESS = BackgroundOperation.PRESS_CONTROL
TYPING = BackgroundOperation.TYPE_TEXT
KEY = BackgroundOperation.KEY_COMBO
SCROLL = BackgroundOperation.SCROLL


class FakeReader:
    def __init__(self):
        self.pumped = 0

    def pump(self, seconds: float = 0.05) -> None:
        self.pumped += 1


class FakeEvents:
    def __init__(self, height: float = 1000.0):
        self.keys, self.typed, self.clicks, self.wheels = [], [], [], []
        self.height = height
        self.sends = True
        self.on_click = None
        self.on_type = None
        self.on_wheel = None

    def press(self, combo: str, pid: int) -> bool:
        self.keys.append((combo, pid))
        return True

    def type_text(self, text: str, pid: int) -> bool:
        self.typed.append((text, pid))
        if self.on_type is not None:
            self.on_type()
        return True

    def click(self, x: float, y: float, pid: int, count: int = 1, button: str = "left") -> bool:
        self.clicks.append((x, y, pid))
        if self.on_click is not None:
            self.on_click()
        return True

    def wheel(self, dy: float, pid: int) -> bool:
        self.wheels.append((dy, pid))
        if self.on_wheel is not None:
            self.on_wheel()
        return self.sends

    def screen_height(self) -> float:
        return self.height


class FakeAS:
    def __init__(self, nodes):
        self.nodes = nodes
        self.actions = {}
        self.performed = []
        self.problem = 0
        self.effect = None

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.actions.get(handle, []))

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        if self.problem:
            return self.problem
        if self.effect is not None:
            self.effect(handle, action)
        return 0

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        return -25205, None


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.refusals = {}
        self.AS = FakeAS(self.nodes)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    attr_raw = attr

    def app_element(self, pid):
        return f"app{int(pid)}"

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name in self.refusals:
            return self.refusals[name]
        node = self.nodes.setdefault(handle, {})
        if name == "AXSelectedText":
            _write_selection(node, value)
        node[name] = value
        return 0


def _write_selection(node, value):
    before = str(node.get("AXValue") or "")
    chosen = str(node.get("AXSelectedText") or "")
    at = before.find(chosen) if chosen else -1
    if at >= 0:
        node["AXValue"] = before[:at] + str(value) + before[at + len(chosen):]
        return
    node["AXValue"] = before + str(value)


def a_button(ax, title="Archivo"):
    ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": title}


def a_field(ax, value="hola", selected=None):
    ax.nodes["f"] = {"AXRole": "AXTextField", "AXValue": value}
    if selected is not None:
        ax.nodes["f"]["AXSelectedText"] = selected


def a_scroll_bar(ax, value=0.0, maximum=1.0):
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["scroll"]}
    ax.nodes["scroll"] = {"AXRole": "AXScrollArea", "AXChildren": [], "AXVerticalScrollBar": "bar"}
    ax.nodes["bar"] = {"AXRole": "AXScrollBar", "AXValue": value, "AXMinValue": 0.0, "AXMaxValue": maximum}


def press_request(frame=(100.0, 100.0, 40.0, 20.0)):
    return Request(target=NOTES, operation=PRESS, handle="b", frame=frame)


def typing_request(text="mundo"):
    return Request(target=NOTES, operation=TYPING, handle="f", text=text)


def key_request(combo):
    return Request(target=NOTES, operation=KEY, combo=combo)


def scroll_request(direction="down"):
    return Request(target=NOTES, operation=SCROLL, direction=direction)


def ports(ax, events=None, stop=lambda: False):
    return Ports(ax, FakeReader(), events, stop)
