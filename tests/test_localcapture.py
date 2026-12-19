from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime import host, vision
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding

FRAME = [0.0, 0.0, 100.0, 100.0]
APP = {"pid": 4, "bundle_id": "org.example.board", "name": "Board"}
MAIL = {"pid": 4, "bundle_id": "com.apple.mail", "name": "Mail"}
BOX = [0.1, 0.1, 0.4, 0.05]
FOUND = [("Draw", BOX)]
POINT = ((50.0, 50.0), (100.0, 100.0))


class Reader:
    def __init__(self) -> None:
        self.front_app = dict(APP)
        self.window = "board"
        self.focused_window = "board"
        self.number = 7
        self.page = None
        self.url = ""
        self.children = None
        self.ax = self

    def actual_front(self) -> dict[str, object] | None:
        return dict(self.front_app) if self.front_app is not None else None

    def app_element(self, pid: int) -> tuple[str, int]:
        return ("app", pid)

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return self.focused_window
        if name == "AXChildren":
            return self.children
        return None

    def attr(self, handle: object, name: str) -> object:
        if name == "AXWindowNumber" and handle == self.window:
            return self.number
        if name == "AXURL" and handle == self.page:
            return self.url
        return None


class Pixels:
    def __init__(self) -> None:
        self.frame = FRAME.copy()
        self.number = 7
        self.image = object()
        self.is_available = True
        self.numbers = None
        self.grab_numbers: list[int] = []
        self.legacy_grabs = 0

    def available(self) -> bool:
        return self.is_available

    def window_of(self, pid: int) -> tuple[int | None, list[float]] | None:
        if pid != APP["pid"]:
            return None
        number = next(self.numbers, None) if self.numbers is not None else self.number
        return number, self.frame.copy()

    def grab(self, pid: int) -> tuple[object, list[float]]:
        self.legacy_grabs += 1
        return object(), [9.0, 9.0, 9.0, 9.0]

    def grab_window(self, number: int) -> object | None:
        self.grab_numbers.append(number)
        return self.image if number == self.number else None


def snapshot(reader: Reader, binding: Binding | None = None, **fields: object) -> Snapshot:
    app = fields.pop("app", dict(APP))
    elements = fields.pop("elements", [])
    return Snapshot(app=app, binding=Binding(reader.window) if binding is None else binding,
                    elements=elements, **fields)


def rich_snapshot(reader: Reader, **fields: object) -> Snapshot:
    return snapshot(reader, elements=[Element(index, "AXButton", "button", f"b{index}") for index in range(1, 13)], **fields)


def augment(snapshot_: Snapshot, reader: Reader, read=None, allowed=None) -> int:
    return vision.augment(snapshot_, read=read or (lambda *args: FOUND),
                          allowed=allowed or (lambda: True), reader=reader)


def point_at(snapshot_: Snapshot, reader: Reader, locate=None, nameless=None, allowed=None) -> Element | None:
    return vision.point_at(snapshot_, reader, "toca el tacho", locate=locate or (lambda *args: POINT),
                           nameless=nameless or (lambda *args: True), allowed=allowed or (lambda: True),
                           prepare=lambda *args: object())


@pytest.fixture(autouse=True)
def setup_host():
    reader, pixels = Reader(), Pixels()
    host.set_host(SimpleNamespace(pixels=pixels))
    yield reader, pixels
    host.set_host(None)


def test_augment_captures_the_verified_window_number_not_the_process(setup_host) -> None:
    reader, pixels = setup_host
    snapshot_ = snapshot(reader)

    added = augment(snapshot_, reader)

    assert added == 1 and snapshot_.elements[0].frame == [10.0, 10.0, 40.0, 5.0]
    assert pixels.grab_numbers == [7] and pixels.legacy_grabs == 0


def test_point_at_captures_the_verified_window_number_not_the_process(setup_host) -> None:
    reader, pixels = setup_host

    element = point_at(rich_snapshot(reader), reader)

    assert element is not None and pixels.grab_numbers == [7] and pixels.legacy_grabs == 0


@pytest.mark.parametrize("entry", ["augment", "point_at"])
def test_another_window_of_the_same_process_during_capture_is_rejected(setup_host, entry: str) -> None:
    reader, pixels = setup_host
    pixels.numbers = iter([7, 8])
    refused = lambda *args: pytest.fail("no read or model call for another window")

    result = augment(snapshot(reader), reader, read=refused) if entry == "augment" else point_at(
        rich_snapshot(reader), reader, locate=refused)

    assert not result and pixels.grab_numbers == [7]


@pytest.mark.parametrize("change", ["binding", "focus", "frame"])
def test_a_change_during_ocr_rejects_the_read_result(setup_host, change: str) -> None:
    reader, pixels = setup_host
    binding = None
    if change == "binding":
        reader.page, reader.children = "page", ["page"]
        reader.url = "https://board.example.org/"
        binding = Binding("board", (0,), "page", reader.url)
    snapshot_ = snapshot(reader, binding=binding)

    def read(image: object, *args: object) -> list[tuple[str, list[float]]]:
        if change == "binding":
            reader.url = "https://other.example.org/"
        elif change == "focus":
            reader.front_app = {"pid": 9, "bundle_id": "org.example.other"}
        else:
            pixels.frame[0] += 1.0
        return FOUND

    assert augment(snapshot_, reader, read=read) == 0 and not any(element.seen for element in snapshot_.elements)


def test_a_binding_mismatch_before_capture_never_grabs(setup_host) -> None:
    reader, pixels = setup_host
    reader.focused_window = "other"

    added = augment(snapshot(reader), reader, read=lambda *args: pytest.fail("no OCR without binding"))

    assert added == 0 and pixels.grab_numbers == []


@pytest.mark.parametrize("change", ["focus", "frame"])
def test_point_at_rechecks_the_window_after_the_model(setup_host, change: str) -> None:
    reader, pixels = setup_host
    calls: list[tuple[object, ...]] = []

    def locate(picture: object, target: str) -> tuple[tuple[float, float], tuple[float, float]]:
        if change == "focus":
            reader.focused_window = "other"
        else:
            pixels.frame[1] += 1.0
        return POINT

    element = point_at(rich_snapshot(reader), reader, locate=locate, nameless=lambda *args: calls.append(args) or True)

    assert element is None and calls == []


@pytest.mark.parametrize("app", [None, {}, {"bundle_id": "org.example.board"},
                                 {"pid": "7", "bundle_id": "org.example.board"},
                                 {"pid": True, "bundle_id": "org.example.board"},
                                 {"pid": 0, "bundle_id": "org.example.board"}])
def test_malformed_or_missing_pid_never_captures(setup_host, app: object) -> None:
    reader, pixels = setup_host
    called: list[str] = []
    refused = lambda name: (lambda *args: called.append(name) or FOUND)

    added = augment(snapshot(reader, app=app), reader, read=refused("read"))
    element = point_at(rich_snapshot(reader, app=app), reader,
                       locate=lambda *args: called.append("locate") or POINT,
                       nameless=lambda *args: called.append("nameless") or True)

    assert added == 0 and element is None and called == []
    assert pixels.grab_numbers == [] and pixels.legacy_grabs == 0


@pytest.mark.parametrize("case", ["sheet", "context_menu", "private"])
def test_scoped_and_private_snapshots_are_refused_before_capture(setup_host, case: str) -> None:
    reader, pixels = setup_host
    fields: dict[str, object] = {"scope": "sheet"} if case == "sheet" else {"context_menu": True}
    if case == "private":
        fields = {"app": dict(MAIL)}
        reader.front_app = dict(MAIL)

    added = augment(snapshot(reader, **fields), reader)
    element = point_at(rich_snapshot(reader, **fields), reader)

    assert added == 0 and element is None and pixels.grab_numbers == []


def test_local_capture_requires_screen_permission(setup_host) -> None:
    reader, pixels = setup_host
    pixels.is_available = False

    added = augment(snapshot(reader), reader)
    element = point_at(rich_snapshot(reader), reader)

    assert added == 0 and element is None and pixels.grab_numbers == []


def test_permission_revoked_during_ocr_stops_before_attaching(setup_host) -> None:
    reader, pixels = setup_host
    snapshot_ = snapshot(reader)
    permission = {"allowed": True}

    def read(image: object, *args: object) -> list[tuple[str, list[float]]]:
        permission["allowed"] = False
        return FOUND

    added = augment(snapshot_, reader, read=read, allowed=lambda: permission["allowed"])

    assert added == 0 and not any(element.seen for element in snapshot_.elements)


def test_explicit_injected_grab_still_uses_the_pid_interface() -> None:
    snapshot_ = Snapshot(app={"pid": 7}, elements=[])
    calls: list[int] = []

    added = vision.augment(snapshot_, grab=lambda pid: calls.append(pid) or (object(), FRAME),
                           read=lambda *args: FOUND, allowed=lambda: True, reader=object())

    assert added == 1 and calls == [7]
