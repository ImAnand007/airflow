from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path
from typing import get_type_hints

import pytest

from runtime.host import base, pointer, recognition
from runtime.host.mac import MacHost

ROOT = Path(__file__).resolve().parent.parent.parent

_LAZY_IMPORT_CHECK = """
import sys
from runtime.host.mac import MacHost
assert MacHost().pixels.pointer_picture(object(), [], (400, 300)) is None
forbidden = ("AppKit", "Quartz", "ApplicationServices", "Foundation", "objc", "Vision")
leaked = [name for name in forbidden if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


class FakePicture:
    def __init__(self, mode: str = "RGB", converted: FakePicture | None = None):
        self.mode = mode
        self.converted = converted
        self.convert_calls: list[str] = []

    def convert(self, mode: str) -> FakePicture:
        self.convert_calls.append(mode)
        return self.converted if self.converted is not None else FakePicture()


class FakeGraphics:
    def __init__(self, cropped: object = None, picture: object = None,
                 crop_error: Exception | None = None, rgb_error: Exception | None = None):
        self.cropped = cropped
        self.picture = picture
        self.crop_error = crop_error
        self.rgb_error = rgb_error
        self.crop_calls: list[tuple[object, list[float], list[float]]] = []
        self.rgb_calls: list[object] = []

    def crop_in_points(self, image: object, window_frame: list[float],
                       element_frame: list[float]) -> object | None:
        self.crop_calls.append((image, window_frame, element_frame))
        if self.crop_error is not None:
            raise self.crop_error

        return self.cropped

    def as_rgb_image(self, image: object) -> object:
        self.rgb_calls.append(image)
        if self.rgb_error is not None:
            raise self.rgb_error

        return self.picture


def _parameters(method: object) -> list[tuple[str, object, object]]:
    parameters = list(inspect.signature(method).parameters.values())
    if parameters and parameters[0].name == "self":
        parameters = parameters[1:]

    return [(parameter.name, parameter.kind, parameter.default) for parameter in parameters]


def test_pixels_read_text_level_default_matches_recognition() -> None:
    host = MacHost()
    protocol_level = inspect.signature(base.Pixels.read_text).parameters["level"]
    adapter_level = inspect.signature(host.pixels.read_text).parameters["level"]
    recognition_level = inspect.signature(recognition.read_text).parameters["level"]

    assert protocol_level.default == recognition_level.default
    assert adapter_level.default == recognition_level.default
    assert protocol_level.kind is adapter_level.kind


def test_pixels_new_methods_match_protocol_signatures_exactly() -> None:
    host = MacHost()

    for name in ("read_text", "recognize_lines", "pointer_picture"):
        assert _parameters(getattr(host.pixels, name)) == _parameters(getattr(base.Pixels, name))


def test_pixels_new_methods_declare_matching_types() -> None:
    host = MacHost()
    protocol_hints = {
        name: get_type_hints(getattr(base.Pixels, name))
        for name in ("read_text", "recognize_lines", "pointer_picture")
    }

    for name, hints in protocol_hints.items():
        assert get_type_hints(getattr(type(host.pixels), name)) == hints

    assert get_type_hints(base.Pixels.recognize_lines)["encoded"] is bytes
    assert get_type_hints(base.Pixels.recognize_lines)["return"] == get_type_hints(
        recognition.recognize_lines)["return"]
    assert protocol_hints["pointer_picture"] == {
        "image": object,
        "frame": list[float],
        "size": tuple[int, int],
        "return": object | None,
    }


def test_pointer_picture_crops_at_point_size_and_keeps_an_rgb_picture() -> None:
    image = object()
    frame = [10.0, 20.0, 400.9, 300.0]
    cropped = object()
    picture = FakePicture("RGB")
    graphics = FakeGraphics(cropped=cropped, picture=picture)

    found = pointer.PictureBuilder(graphics).pointer_picture(image, frame, (400, 300))

    assert found is picture
    assert graphics.crop_calls == [(image, frame, [10.0, 20.0, 400.0, 300.0])]
    assert graphics.rgb_calls == [cropped]


def test_pointer_picture_converts_a_non_rgb_picture_to_rgb() -> None:
    converted = FakePicture("RGB")
    picture = FakePicture("RGBA", converted=converted)
    graphics = FakeGraphics(cropped=object(), picture=picture)

    found = pointer.PictureBuilder(graphics).pointer_picture(
        object(), [0.0, 0.0, 400.0, 300.0], (400, 300))

    assert found is converted
    assert picture.convert_calls == ["RGB"]


def test_pointer_picture_returns_none_when_the_crop_is_missing() -> None:
    graphics = FakeGraphics(cropped=None)

    found = pointer.PictureBuilder(graphics).pointer_picture(
        object(), [0.0, 0.0, 400.0, 300.0], (400, 300))

    assert found is None
    assert graphics.rgb_calls == []


@pytest.mark.parametrize("error", [
    AttributeError("missing"),
    ImportError("missing framework"),
    IndexError("missing frame"),
    OSError("failed"),
    RuntimeError("failed"),
    TypeError("wrong type"),
    ValueError("bad value"),
])
def test_pointer_picture_fails_closed_when_the_crop_raises(error: Exception) -> None:
    graphics = FakeGraphics(cropped=object(), picture=FakePicture(), crop_error=error)

    found = pointer.PictureBuilder(graphics).pointer_picture(
        object(), [0.0, 0.0, 400.0, 300.0], (400, 300))

    assert found is None
    assert graphics.rgb_calls == []


@pytest.mark.parametrize("error", [AttributeError("missing"), ImportError("missing framework"),
                                   OSError("failed"), TypeError("wrong type"), ValueError("bad value")])
def test_pointer_picture_fails_closed_when_conversion_raises(error: Exception) -> None:
    graphics = FakeGraphics(cropped=object(), rgb_error=error)

    found = pointer.PictureBuilder(graphics).pointer_picture(
        object(), [0.0, 0.0, 400.0, 300.0], (400, 300))

    assert found is None


@pytest.mark.parametrize("frame, size", [([], (400, 300)), ([0.0, 0.0, 400.0, 300.0], ()),
                                         ([0.0, 0.0, 400.0, 300.0], (400,))])
def test_pointer_picture_fails_closed_on_unusable_arguments(frame: list[float],
                                                           size: tuple[int, ...]) -> None:
    graphics = FakeGraphics(cropped=object(), picture=FakePicture())

    found = pointer.PictureBuilder(graphics).pointer_picture(object(), frame, size)

    assert found is None
    assert graphics.crop_calls == []


def test_mac_pixels_pointer_picture_fails_closed_without_loading_apple_frameworks() -> None:
    result = subprocess.run([sys.executable, "-c", _LAZY_IMPORT_CHECK], cwd=ROOT,
                            capture_output=True, text=True)

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()
