import pytest

from runtime import lang
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.droprisk import offset_matches
from runtime.fileguard import FileGuard, file_address, stands_for_a_file
from runtime.safety import classify


def _window(destination: str) -> Snapshot:
    source = Element(1, "AXRow", "row", "Example.app", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", destination, frame=[110, 10, 50, 30])
    return Snapshot(app={"bundle_id": "com.apple.finder"}, elements=[source, folder])


@pytest.mark.parametrize("label", ["Applications", "Aplicaciones", "/Applications", "Alias de Aplicaciones"])
def test_an_installation_names_both_ends_in_the_confirmation(label: str) -> None:
    risk = classify(Action("drag", target=1, target2=2), _window(label))

    assert risk is not None and risk.kind == "install"
    for pack in lang.all_packs():
        question = pack.question(risk.kind, risk.what)
        assert "Example.app" in question and label in question and question != risk.what


class SilentHost:
    """An accessibility layer that answers no attribute read at all."""


class AddressHost:
    def __init__(self, address: object) -> None:
        self.address = address

    def attr_raw(self, handle: object, name: str) -> object:
        return self.address if name == "AXURL" else None


def test_an_element_that_carries_a_file_address_stands_for_a_file() -> None:
    row = Element(1, "AXRow", "row", "nota.txt", handle="row")

    assert file_address(AddressHost("file:///Users/ana/nota.txt"), "row") == "file:///Users/ana/nota.txt"
    assert stands_for_a_file(AddressHost("file:///Users/ana/nota.txt"), row)
    assert not stands_for_a_file(AddressHost(None), row)


def test_a_host_that_cannot_be_asked_keeps_the_file_kinds_guarded() -> None:
    row = Element(1, "AXRow", "row", "nota.txt", handle="row")
    button = Element(2, "AXButton", "button", "OK", handle="ok")

    assert stands_for_a_file(SilentHost(), row)
    assert not stands_for_a_file(SilentHost(), button)


@pytest.mark.parametrize("label,kind", [("Applications", "install"), ("Pay", "pay"), ("Create account", "credentials")])
def test_an_offset_cannot_hide_the_destination_of_a_drop(label: str, kind: str) -> None:
    risk = classify(Action("drag", target=1, dx=100, dy=0), _window(label))

    assert risk is not None and risk.kind == kind


def test_an_offset_approval_cannot_follow_a_replaced_destination_with_the_same_name() -> None:
    original = _window("Pay")
    current = _window("Pay")
    for screen in (original, current):
        screen.elements[0].handle = "source"
        screen.elements[1].handle = "first"

    action = Action("drag", target=1, dx=100, dy=0)
    assert offset_matches(action, original, current)

    current.elements[1].handle = "replacement"
    assert not offset_matches(action, original, current)


def test_a_drop_on_a_disguised_secure_field_is_protected() -> None:
    risk = classify(Action("drag", target=1, target2=2), _window("Password"))

    assert risk is not None and risk.kind == "credentials"


def test_drop_on_terminal_element_is_detected() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30])
    terminal_row = Element(2, "AXRow", "row", "Terminal", frame=[110, 10, 50, 30])
    snap = Snapshot(app={"bundle_id": "com.apple.finder"}, elements=[source, terminal_row])

    risk = classify(Action("drag", target=1, target2=2), snap)

    assert risk is not None and risk.kind == "terminal"


def test_offset_drag_over_trash_is_detected() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30])
    trash = Element(2, "AXRow", "row", "Trash", frame=[110, 10, 60, 30])
    snap = Snapshot(app={"bundle_id": "com.apple.finder"}, elements=[source, trash])

    risk = classify(Action("drag", target=1, dx=120, dy=0), snap)

    assert risk is not None and risk.kind == "delete"


def test_finder_drag_without_destination_is_not_a_risk() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", "Downloads", frame=[110, 10, 60, 30])
    snap = Snapshot(app={"bundle_id": "com.apple.finder"}, elements=[source, folder])

    risk = classify(Action("drag", target=1, dx=0, dy=200), snap)

    assert risk is None


def test_a_drop_on_a_directory_alias_of_applications_is_an_install() -> None:
    risk = classify(Action("drag", target=1, target2=2), _window("Alias de Aplicaciones"))

    assert risk is not None and risk.kind == "install"


class HitScreen:
    def __init__(self) -> None:
        self.selected = ["source"]
        self.hits = {35: "source-name", 135: "folder"}

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        return self.hits.get(x)

    def attr_raw(self, handle: str, name: str) -> object:
        if name == "AXSelectedRows" and handle == "list":
            return self.selected
        if name == "AXParent":
            return {"source-name": "source", "source": "list"}.get(handle)

        return None


@pytest.mark.parametrize("changed", ["source", "folder", "selection", "zoom", None])
def test_a_file_drag_requires_exact_hits_and_a_single_selected_source(changed: str | None) -> None:
    source, destination = _window("Applications").elements
    source.handle, destination.handle = "source", "folder"
    screen = HitScreen()
    if changed == "selection":
        screen.selected.append("other")
    if changed == "zoom":
        destination.subrole = "AXZoomButton"
    if changed in ("source", "folder"):
        screen.hits[35 if changed == "source" else 135] = "replacement"

    assert FileGuard(screen, 1).matches(source, destination) is (changed is None)


def test_an_approved_finder_install_dispatches_only_the_requested_drag() -> None:
    from runtime.executor import DONE, Executor, Result
    from runtime.safety import AllowAll, Risk

    screen = _window("Applications")
    screen.app["pid"] = 1
    source, destination = screen.elements
    source.handle, destination.handle = "source", "folder"
    events: list[str] = []

    class Reader:
        @property
        def ax(self) -> "Reader":
            return self

        def front(self) -> dict[str, object]:
            return screen.app

        def attrs(self, handle: str, names: list[str]) -> dict[str, str]:
            element = source if handle == source.handle else destination
            return {"AXRole": element.role, "AXTitle": element.label}

        def window(self, pid: int, limits: object) -> tuple[dict[str, object], dict[str, object]]:
            rows = [{"role": row.role, "title": row.label, "_ax": row.handle} for row in screen.elements]
            return {"tree": {"role": "AXWindow", "children": rows}}, {}

    class Confirm(AllowAll):
        def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
            events.append(risk.kind)
            return True

    class Recorder(Executor):
        def _do_drag(self, action: Action, element: Element, snapshot: Snapshot, risk: Risk) -> Result:
            events.append(action.line())
            return Result(DONE, action.line(), risk=risk.kind)

    action = Action("drag", target=1, target2=2)
    outcome = Recorder(Reader(), Confirm()).run(action, screen, "en")

    assert outcome.status == DONE and events == ["install", action.line()]
