from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime import host, nameless, vision
from runtime.axtree import Element, Snapshot

PID = 7
FRAME = [100.0, 50.0, 1200.0, 700.0]


class PlainScreen:
    def __init__(self, attributes: dict | None = None, handle: object = "element") -> None:
        self.attributes = {"AXRole": "AXButton", **(attributes or {})}
        self.handle = handle
        self.calls: list[tuple] = []

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        self.calls.append(("element_at", pid, x, y))
        return self.handle

    def attrs(self, handle: object, names) -> dict:
        self.calls.append(("attrs", handle, tuple(names)))
        return {name: self.attributes.get(name) for name in names}


class LegacyReader:
    pass


class BrokenScreen:
    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.calls = 0

    def element_at(self, pid: int, x: float, y: float) -> object:
        self.calls += 1
        raise self.failure

    def attrs(self, handle: object, names) -> dict:
        self.calls += 1
        return {}


class FakeHost:
    def __init__(self, screen: object) -> None:
        self.screen = screen


def is_nameless(attributes: dict, role: str = "AXButton") -> bool:
    screen = PlainScreen({"AXRole": role, **attributes})
    return nameless.nameless_control_at(LegacyReader(), PID, 10.0, 20.0, screen=screen)


def rich_snapshot(**fields) -> Snapshot:
    elements = [Element(id=index + 1, role="AXButton", kind="button", label=f"b{index}") for index in range(12)]
    app = {"pid": PID, "bundle_id": "com.example.app", "name": "Example"}
    return Snapshot(app=app, elements=elements, **fields)


class FakeImage:
    size = (992, 576)


def screen_point() -> tuple[float, float]:
    return 100 + 181 / 992 * 1200, 50 + 47 / 576 * 700


def pointing_kwargs(**overrides) -> dict:
    options = {
        "grab": lambda pid: (FakeImage(), FRAME),
        "locate": lambda image, target: ((181.0, 47.0), (992.0, 576.0)),
        "nameless": lambda reader, pid, x, y: True,
        "allowed": lambda: True,
    }
    options.update(overrides)
    return options


@pytest.mark.parametrize("role", sorted(nameless.PRESSABLE_ROLES))
def test_pressable_roles_without_a_name_are_trusted(role: str) -> None:
    assert is_nameless({}, role)


@pytest.mark.parametrize("role", ["AXGroup", "AXToolbar", "AXUnknown", "AXTabGroup"])
def test_layout_containers_are_not_trusted_without_a_name(role: str) -> None:
    assert not is_nameless({}, role)
    assert role not in nameless.PRESSABLE_ROLES


@pytest.mark.parametrize("role", ["AXWindow", "AXScrollArea", "AXStaticText"])
def test_non_pressable_roles_are_not_trusted(role: str) -> None:
    assert not is_nameless({}, role)


@pytest.mark.parametrize("attribute", ["AXTitle", "AXDescription", "AXHelp"])
def test_a_stripped_nonempty_naming_attribute_names_the_control(attribute: str) -> None:
    assert not is_nameless({attribute: "  Save  "})


def test_blank_naming_attributes_leave_the_control_nameless() -> None:
    assert is_nameless({"AXTitle": "   ", "AXDescription": None, "AXHelp": ""})


def test_a_stripped_nonempty_textual_value_names_the_control() -> None:
    assert not is_nameless({"AXValue": "  Save changes  "})


def test_blank_values_are_not_names() -> None:
    assert is_nameless({"AXValue": "   "})
    assert is_nameless({"AXValue": None})


@pytest.mark.parametrize("value", [0, 1, 2.5, True, False, "0", "1", " 42 ", "1.5", "true", "FALSE"])
def test_numeric_and_boolean_values_are_states_not_names(value: object) -> None:
    assert is_nameless({"AXValue": value})


def test_the_injected_screen_adapter_is_the_only_access_used() -> None:
    screen = PlainScreen({"AXRole": "AXButton"})

    assert nameless.nameless_control_at(LegacyReader(), PID, 10.0, 20.0, screen=screen)
    assert screen.calls[0] == ("element_at", PID, 10.0, 20.0)
    assert screen.calls[1][0] == "attrs" and "AXValue" in screen.calls[1][2]


def test_a_plain_adapter_passed_as_the_reader_is_used() -> None:
    screen = PlainScreen({"AXRole": "AXButton"})

    assert nameless.nameless_control_at(screen, PID, 10.0, 20.0)


def test_a_reader_without_hit_testing_falls_back_to_the_host_screen() -> None:
    screen = PlainScreen({"AXRole": "AXButton"})
    host.set_host(FakeHost(screen))
    try:
        found = nameless.nameless_control_at(LegacyReader(), PID, 10.0, 20.0)
        wrapped = vision.nameless_control_at(LegacyReader(), PID, 10.0, 20.0)
    finally:
        host.set_host(None)

    assert found and wrapped
    assert [call[0] for call in screen.calls] == ["element_at", "attrs", "element_at", "attrs"]


class MissingElementAt:
    def __init__(self) -> None:
        self.element_at = None
        self.attrs_called = False

    def attrs(self, handle: object, names) -> dict:
        self.attrs_called = True
        return {}


class MissingAttrs:
    def __init__(self) -> None:
        self.attrs = None
        self.element_called = False

    def element_at(self, pid: int, x: float, y: float) -> object:
        self.element_called = True
        return "element"


def test_an_adapter_without_both_screen_methods_is_not_used() -> None:
    missing_element = MissingElementAt()
    missing_attrs = MissingAttrs()

    assert not nameless.nameless_control_at(LegacyReader(), PID, 1.0, 2.0, screen=missing_element)
    assert not nameless.nameless_control_at(LegacyReader(), PID, 1.0, 2.0, screen=missing_attrs)
    assert not missing_element.attrs_called
    assert not missing_attrs.element_called


def test_no_element_under_the_point_is_not_trusted() -> None:
    screen = PlainScreen(handle=None)

    assert not nameless.nameless_control_at(LegacyReader(), PID, 1.0, 2.0, screen=screen)
    assert [call[0] for call in screen.calls] == ["element_at"]


def test_a_failing_screen_adapter_fails_closed() -> None:
    screen = BrokenScreen(RuntimeError("accessibility unavailable"))

    assert not nameless.nameless_control_at(LegacyReader(), PID, 1.0, 2.0, screen=screen)


def test_attributes_that_are_not_a_mapping_fail_closed() -> None:
    screen = SimpleNamespace(element_at=lambda pid, x, y: "element", attrs=lambda handle, names: ["broken"])

    assert not nameless.nameless_control_at(LegacyReader(), PID, 1.0, 2.0, screen=screen)


@pytest.mark.parametrize("scope", ["sheet", "context menu"])
def test_a_scoped_snapshot_is_refused_before_capturing_or_asking_the_model(scope: str) -> None:
    refused = pointing_kwargs(
        grab=lambda pid: pytest.fail("no capture for a scoped snapshot"),
        locate=lambda image, target: pytest.fail("no model call for a scoped snapshot"),
        nameless=lambda reader, pid, x, y: pytest.fail("no hit test for a scoped snapshot"),
    )

    assert vision.point_at(rich_snapshot(scope=scope), LegacyReader(), "toca el tacho", **refused) is None


def test_a_sensitive_snapshot_is_refused_before_capturing_or_asking_the_model() -> None:
    refused = pointing_kwargs(
        grab=lambda pid: pytest.fail("no capture for a sensitive snapshot"),
        locate=lambda image, target: pytest.fail("no model call for a sensitive snapshot"),
        nameless=lambda reader, pid, x, y: pytest.fail("no hit test for a sensitive snapshot"),
    )
    snapshot = rich_snapshot(window="Password settings")

    assert vision.point_at(snapshot, LegacyReader(), "toca el tacho", **refused) is None


def test_permission_revoked_before_returning_rejects_the_pointed_element() -> None:
    permission = {"allowed": True}

    def revoke(reader: object, pid: int, x: float, y: float) -> bool:
        permission["allowed"] = False
        return True

    element = vision.point_at(
        rich_snapshot(),
        LegacyReader(),
        "toca el tacho",
        **pointing_kwargs(nameless=revoke, allowed=lambda: permission["allowed"]),
    )

    assert element is None


def test_point_at_uses_the_host_screen_when_the_reader_cannot_hit_test() -> None:
    screen = PlainScreen({"AXRole": "AXButton"})
    host.set_host(FakeHost(screen))
    try:
        element = vision.point_at(
            rich_snapshot(),
            LegacyReader(),
            "toca el tacho",
            **pointing_kwargs(nameless=vision.nameless_control_at),
        )
    finally:
        host.set_host(None)

    x, y = screen_point()
    assert element is not None
    assert element.frame == [round(x - 12, 1), round(y - 12, 1), 24.0, 24.0]
    assert screen.calls[0] == ("element_at", PID, x, y)


def test_an_injected_nameless_callable_is_preserved() -> None:
    called = []

    def nameless_here(reader: object, pid: int, x: float, y: float) -> bool:
        called.append((reader, pid, x, y))
        return True

    reader = LegacyReader()
    element = vision.point_at(rich_snapshot(), reader, "toca el tacho",
                              **pointing_kwargs(nameless=nameless_here))

    assert element is not None
    assert len(called) == 1 and called[0][0] is reader and called[0][1] == PID
