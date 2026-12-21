from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from PIL import Image

from runtime import host, pixels, vision
from runtime.axtree import Snapshot
from runtime.host.levels import UI_LEVEL, Label
from runtime.incremental.adapter import NativeOcrCache, NativeOcrTools
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels

APP = {"pid": 7, "bundle_id": "com.google.Chrome", "name": "Chrome"}
SIZE = (200, 100)
FRAME = [0.0, 0.0, 200.0, 100.0]
BOX = [0.1, 0.1, 0.4, 0.05]


@dataclass(frozen=True)
class FakeNativeHandle:
    width: int
    height: int
    raw: bytes


class FakeGraphics:
    def __init__(self) -> None:
        self.conversions = 0
        self.crops: list[tuple[object, tuple[int, int, int, int]]] = []
        self.cropped: object = None
        self.wrong_crop = False

    def size(self, image: object) -> tuple[int, int] | None:
        return (image.width, image.height) if isinstance(image, FakeNativeHandle) else None

    def to_picture(self, image: object) -> Image.Image | None:
        self.conversions += 1
        if not isinstance(image, FakeNativeHandle):
            return None

        return pixels.decode_rgb_image(image.raw, (image.width, image.height), image.width * 4)

    def crop(self, image: object, box: tuple[int, int, int, int]) -> object | None:
        self.crops.append((image, box))
        if not isinstance(image, FakeNativeHandle):
            return None

        left, top, right, bottom = box
        rows = [image.raw[(row * image.width + left) * 4:(row * image.width + right) * 4]
                for row in range(top, bottom)]
        width, height = right - left, bottom - top
        if self.wrong_crop:
            width, height = width - 1, height

        self.cropped = FakeNativeHandle(width, height, b"".join(rows)[:width * height * 4])
        return self.cropped


class NativeReader:
    def __init__(self, *results: list[Label], on_read: object = None) -> None:
        self.results = list(results)
        self.handles: list[object] = []
        self.calls: list[tuple[object, float, int, str]] = []
        self.on_read = on_read

    def __call__(self, image: object, languages: object = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
        assert isinstance(image, FakeNativeHandle)
        self.handles.append(image)
        self.calls.append((languages, min_confidence, max_words_per_line, level))
        if callable(self.on_read):
            self.on_read()

        return self.results.pop(0) if self.results else []


def native(picture: Image.Image) -> FakeNativeHandle:
    rgb = picture.convert("RGB").tobytes()
    raw = bytearray()
    for index in range(0, len(rgb), 3):
        red, green, blue = rgb[index:index + 3]
        raw.extend((blue, green, red, 255))

    return FakeNativeHandle(picture.width, picture.height, bytes(raw))


def picture(color: tuple[int, int, int] = (10, 20, 30)) -> Image.Image:
    return Image.new("RGB", SIZE, color)


def changed_picture() -> Image.Image:
    changed = picture()
    changed.putpixel((40, 40), (11, 20, 30))

    return changed


def snapshot(**fields: object) -> Snapshot:
    app = fields.pop("app", dict(APP))
    binding = fields.pop("binding", BOARD)
    window = fields.pop("window", "Board")

    return Snapshot(app=app, window=window, binding=binding, elements=[], **fields)


def setup(image: object) -> tuple[PictureReader, WindowPixels]:
    reader = PictureReader(snapshot())
    window_pixels = WindowPixels(APP["pid"], image, FRAME.copy())
    host.set_host(SimpleNamespace(pixels=window_pixels))

    return reader, window_pixels


def make_cache(graphics: FakeGraphics, *results: list[Label], on_read: object = None
               ) -> tuple[NativeOcrCache, NativeReader]:
    native_reader = NativeReader(*results, on_read=on_read)
    return NativeOcrCache(NativeOcrTools(graphics=graphics, read=native_reader)), native_reader


def augment(snapshot_: Snapshot, reader: PictureReader, cache: NativeOcrCache, fallback: object = None,
            allowed: object = None, scaler: object = None) -> int:
    read = fallback if fallback is not None else (lambda *args: pytest.fail("unexpected full read"))
    allow = allowed if allowed is not None else (lambda: True)
    scale = scaler if scaler is not None else (lambda image, frame: image)

    return vision.augment(snapshot_, read=read, allowed=allow, reader=reader, scaler=scale, incremental=cache)


@pytest.fixture(autouse=True)
def reset_host():
    yield
    host.set_host(None)


def test_unchanged_verified_capture_reuses_cached_labels_without_a_native_read() -> None:
    reader, _ = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("Draw", BOX)])

    assert augment(snapshot(), reader, cache) == 1
    second = snapshot()
    assert augment(second, reader, cache) == 1

    assert len(native_reader.handles) == 1
    assert isinstance(native_reader.handles[0], FakeNativeHandle)
    assert native_reader.calls == [(("es-ES", "en-US"), 0.4, 1, UI_LEVEL)]
    assert graphics.conversions == 2
    assert [element.label for element in second.elements] == ["Draw"]


def test_localized_change_crops_the_original_native_handle_and_merges_labels() -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("Keep", [0.8, 0.8, 0.1, 0.1]), ("Gone", [0.1, 0.1, 0.1, 0.1])],
                                      [("Save", [0.25, 0.25, 0.25, 0.125])])
    assert augment(snapshot(), reader, cache) == 2
    window_pixels.image = native(changed_picture())
    second = snapshot()

    assert augment(second, reader, cache) == 2

    assert graphics.crops == [(window_pixels.image, (8, 8, 88, 88))]
    assert native_reader.handles[1] is graphics.cropped
    assert (native_reader.handles[1].width, native_reader.handles[1].height) == (80, 80)
    assert [element.label for element in second.elements] == ["Keep", "Save"]


def test_crop_failure_falls_back_to_reading_the_original_native_handle() -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    graphics.wrong_crop = True
    cache, native_reader = make_cache(graphics, [("Old", [0.8, 0.8, 0.1, 0.1])], [("Fresh", BOX)])
    assert augment(snapshot(), reader, cache) == 1
    window_pixels.image = native(changed_picture())
    second = snapshot()

    assert augment(second, reader, cache) == 1

    assert len(graphics.crops) == 1 and native_reader.handles[1].width == SIZE[0]
    assert [element.label for element in second.elements] == ["Fresh"]


def test_unsupported_capture_falls_back_to_full_read_and_clears_cache() -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("First", BOX)], [("Again", BOX)])
    assert augment(snapshot(), reader, cache) == 1
    unsupported = object()
    window_pixels.image = unsupported
    fallback_images: list[object] = []

    second = snapshot()
    added = augment(second, reader, cache,
                    fallback=lambda image, *args: fallback_images.append(image) or [("Fallback", BOX)])
    assert added == 1 and [element.label for element in second.elements] == ["Fallback"]
    assert fallback_images == [unsupported] and len(native_reader.handles) == 1

    window_pixels.image = native(picture())
    assert augment(snapshot(), reader, cache) == 1
    assert len(native_reader.handles) == 2


@pytest.mark.parametrize("case", ["private", "sensitive", "binding", "permission"])
def test_guarded_or_ineligible_snapshot_clears_cache(case: str) -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("First", BOX)], [("Again", BOX)])
    assert augment(snapshot(), reader, cache) == 1
    fields: dict[str, object] = {}
    allowed = lambda: True
    if case == "private":
        fields["app"] = dict(APP, bundle_id="com.apple.mail")
    elif case == "sensitive":
        fields["window"] = "Password settings"
    elif case == "binding":
        fields["binding"] = None
    else:
        allowed = lambda: False

    assert augment(snapshot(**fields), reader, cache, allowed=allowed) == 0
    assert window_pixels.grabs == 1 and len(native_reader.handles) == 1
    assert augment(snapshot(), reader, cache) == 1
    assert len(native_reader.handles) == 2


def test_missing_frame_falls_back_and_clears_the_cache() -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("First", BOX)], [("Again", BOX)])
    assert augment(snapshot(), reader, cache) == 1
    window_pixels.frame = [0.0, 0.0, 0.0, 0.0]

    assert augment(snapshot(), reader, cache, fallback=lambda *args: []) == 0
    assert len(native_reader.handles) == 1
    window_pixels.frame = FRAME.copy()
    assert augment(snapshot(), reader, cache) == 1
    assert len(native_reader.handles) == 2


@pytest.mark.parametrize("case", ["revoked", "stale"])
def test_post_read_rejection_clears_cache(case: str) -> None:
    reader, window_pixels = setup(native(picture()))
    graphics = FakeGraphics()
    permission, reads = {"allowed": True}, {"count": 0}
    original = reader.snapshot

    def reject_once() -> None:
        reads["count"] += 1
        if reads["count"] != 2:
            return

        if case == "revoked":
            permission["allowed"] = False
        else:
            reader.snapshot = Snapshot(app={"pid": 9, "bundle_id": "org.example.other"}, binding=BOARD)

    cache, native_reader = make_cache(graphics, [("First", [0.8, 0.8, 0.1, 0.1])], [("Changed", BOX)],
                                      [("Again", BOX)], on_read=reject_once)
    assert augment(snapshot(), reader, cache, allowed=lambda: permission["allowed"]) == 1
    window_pixels.image = native(changed_picture())
    stale = snapshot()

    assert augment(stale, reader, cache, allowed=lambda: permission["allowed"]) == 0 and not stale.elements
    permission["allowed"] = True
    reader.snapshot = original
    fresh = snapshot()
    assert augment(fresh, reader, cache) == 1
    assert [element.label for element in fresh.elements] == ["Again"]
    assert len(native_reader.handles) == 3 and native_reader.handles[1].width == 80


def test_sensitive_native_reading_is_rejected_and_not_cached() -> None:
    reader, _ = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("Enter your password", BOX)], [("Safe", BOX)])
    rejected = snapshot()

    assert augment(rejected, reader, cache) == 0 and not rejected.elements
    assert "password" not in rejected.serialize(private=False).lower()
    assert augment(snapshot(), reader, cache) == 1
    assert len(native_reader.handles) == 2


def test_natural_scaling_is_kept_and_clears_the_cache_when_scaling_changes_the_image() -> None:
    reader, _ = setup(native(picture()))
    graphics = FakeGraphics()
    cache, native_reader = make_cache(graphics, [("First", BOX)], [("Again", BOX)])
    assert augment(snapshot(), reader, cache) == 1
    scaled = object()
    fallback_images: list[object] = []

    added = augment(snapshot(), reader, cache, scaler=lambda image, frame: scaled,
                    fallback=lambda image, *args: fallback_images.append(image) or [("Scaled", BOX)])
    assert added == 1 and fallback_images == [scaled]
    assert len(native_reader.handles) == 1
    assert augment(snapshot(), reader, cache) == 1
    assert len(native_reader.handles) == 2
