from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from runtime import host, vision
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.host import ocr_scale

FRAME = [100.0, 200.0, 400.0, 300.0]
BOX = [0.1, 0.2, 0.4, 0.05]
PLACED = [140.0, 260.0, 160.0, 15.0]
FOUND = [("Draw", BOX)]
APP = {"pid": 4, "bundle_id": "org.example.board", "name": "Board"}
MAIL = {"pid": 4, "bundle_id": "com.apple.mail", "name": "Mail"}
SOURCE = object()
SCALED = object()


@dataclass(frozen=True)
class FakeImage:
    width: int
    height: int


class FakeGraphics:
    def __init__(self) -> None:
        self.scale_calls: list[tuple[object, int, int]] = []

    def image_size(self, image: object) -> tuple[int, int] | None:
        if isinstance(image, FakeImage):
            return image.width, image.height

        return None

    def scale_image(self, image: object, width: int, height: int) -> object | None:
        self.scale_calls.append((image, width, height))

        return FakeImage(width, height)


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
        self.image = SOURCE
        self.is_available = True
        self.grab_numbers: list[int] = []

    def available(self) -> bool:
        return self.is_available

    def window_of(self, pid: int) -> tuple[int | None, list[float]] | None:
        if pid != APP["pid"]:
            return None

        return self.number, self.frame.copy()

    def grab(self, pid: int) -> tuple[object, list[float]]:
        raise AssertionError("the verified window number is required")

    def grab_window(self, number: int) -> object | None:
        self.grab_numbers.append(number)

        return self.image if number == self.number else None


class Scaler:
    def __init__(self, scaled: object = SCALED, on_scale: Callable[[], None] | None = None) -> None:
        self.scaled = scaled
        self.on_scale = on_scale
        self.calls: list[tuple[object, list[float]]] = []

    def __call__(self, image: object, frame: list[float]) -> object:
        self.calls.append((image, list(frame)))
        if self.on_scale is not None:
            self.on_scale()

        return self.scaled


class Ocr:
    def __init__(self, found: list[tuple[str, list[float]]] | None = None,
                 on_read: Callable[[], None] | None = None) -> None:
        self.found = FOUND if found is None else found
        self.on_read = on_read
        self.calls: list[tuple[object, list[str], float, int]] = []

    def __call__(self, image: object, languages: list[str], min_confidence: float,
                 max_words_per_line: int) -> list[tuple[str, list[float]]]:
        self.calls.append((image, list(languages), min_confidence, max_words_per_line))
        if self.on_read is not None:
            self.on_read()

        return [(text, list(box)) for text, box in self.found]


@pytest.fixture(autouse=True)
def setup_host():
    reader, pixels = Reader(), Pixels()
    host.set_host(SimpleNamespace(pixels=pixels))
    yield reader, pixels
    host.set_host(None)


def snapshot(reader: Reader, **fields: object) -> Snapshot:
    app = fields.pop("app", dict(APP))

    return Snapshot(app=app, binding=Binding(reader.window), elements=[], **fields)


def test_a_captured_window_is_scaled_for_whole_line_local_ocr_and_keeps_its_frame(setup_host) -> None:
    reader, pixels = setup_host
    snapshot_ = snapshot(reader)
    scaler, ocr = Scaler(), Ocr()

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: True, reader=reader, scaler=scaler)

    assert added == 1 and snapshot_.elements[0].frame == PLACED
    assert scaler.calls == [(SOURCE, FRAME)] and pixels.grab_numbers == [7]
    assert len(ocr.calls) == 1 and ocr.calls[0][0] is SCALED
    assert ocr.calls[0][3] == 1


def test_a_retina_image_is_read_without_being_rescaled(setup_host) -> None:
    reader, pixels = setup_host
    image = FakeImage(800, 600)
    pixels.image = image
    graphics = FakeGraphics()
    ocr = Ocr()

    def scale(found: object, frame: list[float]) -> object:
        return ocr_scale.scale_for_text(found, frame, graphics=graphics)

    added = vision.augment(snapshot(reader), read=ocr, allowed=lambda: True, reader=reader, scaler=scale)

    assert added == 1 and graphics.scale_calls == []
    assert len(ocr.calls) == 1 and ocr.calls[0][0] is image


def test_a_one_x_image_is_upscaled_before_local_ocr(setup_host) -> None:
    reader, pixels = setup_host
    image = FakeImage(400, 300)
    pixels.image = image
    graphics = FakeGraphics()
    ocr = Ocr()

    def scale(found: object, frame: list[float]) -> object:
        return ocr_scale.scale_for_text(found, frame, graphics=graphics)

    added = vision.augment(snapshot(reader), read=ocr, allowed=lambda: True, reader=reader, scaler=scale)

    assert added == 1 and graphics.scale_calls == [(image, 800, 600)]
    assert ocr.calls[0][0] == FakeImage(800, 600)


def test_when_the_scaler_keeps_the_original_image_the_window_is_read_once(setup_host) -> None:
    reader, _ = setup_host
    scaler, ocr = Scaler(scaled=SOURCE), Ocr()

    added = vision.augment(snapshot(reader), read=ocr, allowed=lambda: True, reader=reader, scaler=scaler)

    assert added == 1 and scaler.calls == [(SOURCE, FRAME)]
    assert len(ocr.calls) == 1 and ocr.calls[0][0] is SOURCE


def test_permission_revoked_during_scaling_stops_before_ocr(setup_host) -> None:
    reader, _ = setup_host
    snapshot_ = snapshot(reader)
    permission = {"allowed": True}
    scaler = Scaler(on_scale=lambda: permission.update(allowed=False))
    ocr = Ocr()

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: permission["allowed"],
                           reader=reader, scaler=scaler)

    assert added == 0 and scaler.calls == [(SOURCE, FRAME)]
    assert ocr.calls == [] and not snapshot_.elements


def test_a_window_change_during_scaling_stops_before_ocr(setup_host) -> None:
    reader, pixels = setup_host
    snapshot_ = snapshot(reader)
    scaler = Scaler(on_scale=lambda: pixels.frame.__setitem__(0, pixels.frame[0] + 1.0))
    ocr = Ocr()

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: True, reader=reader, scaler=scaler)

    assert added == 0 and ocr.calls == [] and not snapshot_.elements
    assert snapshot_.stats["vision"]["added"] == 0


def test_a_window_change_during_scaled_ocr_rejects_the_reading(setup_host) -> None:
    reader, pixels = setup_host
    snapshot_ = snapshot(reader)
    ocr = Ocr(on_read=lambda: pixels.frame.__setitem__(1, pixels.frame[1] + 1.0))

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: True, reader=reader, scaler=Scaler())

    assert added == 0 and not snapshot_.elements
    assert snapshot_.stats["vision"]["added"] == 0


def test_a_sensitive_label_read_only_after_scaling_is_never_attached(setup_host) -> None:
    reader, _ = setup_host
    snapshot_ = snapshot(reader)
    ocr = Ocr(found=[("Safe", BOX), ("Enter your password", BOX)])

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: True, reader=reader, scaler=Scaler())

    assert added == 0 and not snapshot_.elements
    assert "password" not in snapshot_.serialize(private=False).lower()


@pytest.mark.parametrize("case", ["private", "sensitive", "sheet", "context_menu"])
def test_guarded_snapshots_never_scale_capture_or_read(setup_host, case: str) -> None:
    reader, pixels = setup_host
    fields: dict[str, object] = {}
    if case == "private":
        reader.front_app = dict(MAIL)
        fields["app"] = dict(MAIL)
    elif case == "sensitive":
        fields["window"] = "Password settings"
    elif case == "sheet":
        fields["scope"] = "sheet"
    else:
        fields["context_menu"] = True

    scaler, ocr = Scaler(), Ocr()
    snapshot_ = snapshot(reader, **fields)

    added = vision.augment(snapshot_, read=ocr, allowed=lambda: True, reader=reader, scaler=scaler)

    assert added == 0 and scaler.calls == [] and ocr.calls == []
    assert pixels.grab_numbers == []


def test_an_injected_grab_is_read_without_scaling() -> None:
    snapshot_ = Snapshot(app={"pid": 7}, elements=[])
    image = SOURCE
    scaler, ocr = Scaler(), Ocr()

    def grab(pid: int) -> tuple[object, list[float]]:
        return image, FRAME.copy()

    added = vision.augment(snapshot_, grab=grab, read=ocr, allowed=lambda: True, scaler=scaler)

    assert added == 1 and scaler.calls == []
    assert len(ocr.calls) == 1 and ocr.calls[0][0] is image


def test_a_custom_reader_without_an_injected_scaler_keeps_the_capture_untouched(setup_host) -> None:
    reader, _ = setup_host
    ocr = Ocr()

    added = vision.augment(snapshot(reader), read=ocr, allowed=lambda: True, reader=reader)

    assert added == 1 and len(ocr.calls) == 1 and ocr.calls[0][0] is SOURCE
