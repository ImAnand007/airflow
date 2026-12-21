from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from runtime.binding import Binding
from runtime.frames.encode import grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
from runtime.frames.schema import Thumbnail
from runtime.picturescreen import Captured
from runtime.realtime.pictures import NOT_PICTURED_MESSAGE, ScreenPictures
from runtime.snapshot import Element, Snapshot


class FakePixels:
    """The pixel source a capture carries: it turns the host's raw capture into a Pillow picture."""

    def __init__(self, convert: Callable[[object], object | None] | None = None) -> None:
        self.convert = convert if convert is not None else (lambda image: image)

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """The picture the host makes of the captured image, or None when it cannot make one."""
        return self.convert(image)


class FakeScreen:
    """A screen that hands over one verified capture of the window in front."""

    def __init__(self, image: object, pixels: FakePixels | None = None) -> None:
        self.image = image
        self.pixels = pixels if pixels is not None else FakePixels()
        self.captures = 0
        self.number: int | None = WINDOW_NUMBER

    def is_enabled(self) -> bool:
        """Whether a picture may be taken: the test's consent is not asked here."""
        return True

    def read(self) -> Snapshot:
        """The verified read of the window in front, used for the send-time recheck."""
        return window()

    def grab(self, context: object) -> tuple[object, list[float]]:
        """The capture and its frame, as the look path takes them."""
        return self.image, WINDOW_FRAME

    def capture(self, context: object) -> Captured:
        """The verified capture of the window in front."""
        self.captures += 1
        return Captured(self.image, WINDOW_FRAME, self.pixels, self.number)

    def is_safe_text(self, captured: Captured) -> bool:
        """Accept the capture's text as safe."""
        return True

    def is_current(self, context: object, selected: tuple[int, list[float]]) -> bool:
        """Accept the selected window and frame as still current."""
        return True


class PartialScreen:
    """A screen provider that lacks one required capability."""

    def __init__(self, image: object) -> None:
        self.screen = FakeScreen(image)

    def is_enabled(self) -> bool:
        return True

    def read(self) -> Snapshot:
        return window()

    def capture(self, context: object) -> Captured:
        return self.screen.capture(context)

    def grab(self, context: object) -> tuple[object, list[float] | None]:
        return self.screen.grab(context)


class ScreenWithoutSafeText(PartialScreen):
    def is_current(self, context: object, selected: tuple[int, list[float]]) -> bool:
        return True


class ScreenWithoutCurrent(PartialScreen):
    def is_safe_text(self, captured: Captured) -> bool:
        return True


WINDOW_FRAME = [0.0, 0.0, 200.0, 100.0]
WINDOW_NUMBER = 1
POLICY = replace(policy_for(None), heartbeat_in_seconds=3600.0)


_BINDING = Binding(window=object())


def window() -> Snapshot:
    """A verified read of a window in front: an app, a window and the binding to it."""
    return Snapshot(app={"name": "Fake", "bundle_id": "com.example.fake", "pid": 1},
                    window="Fake window",
                    elements=[Element(id=1, role="AXButton", kind="button", label="Go")],
                    stats={"window": {}}, binding=_BINDING)


def window_with_no_identity() -> Snapshot:
    return Snapshot(app={"name": "Fake", "bundle_id": "com.example.fake", "pid": 1}, window="Fake window")


def blank_window() -> Image.Image:
    return Image.new("RGB", (200, 100), "white")


def changed_window() -> Image.Image:
    image = blank_window()
    ImageDraw.Draw(image).rectangle((10, 10, 40, 40), fill="black")

    return image


def pictures_of(image: object, read=window, allowed=None,
                pixels: FakePixels | None = None) -> tuple[ScreenPictures, FakeScreen]:
    screen = FakeScreen(image, pixels)
    permitted = (lambda: True) if allowed is None else allowed

    return ScreenPictures(read_screen=read, screen=screen, policy=POLICY, gate=ChangeGate(POLICY),
                          allowed=permitted, clock=time.monotonic), screen


def test_a_window_is_pictured_as_jpeg() -> None:
    pictures, _ = pictures_of(blank_window())

    data = pictures()

    assert data is not None
    assert data.startswith(b"\xff\xd8")


def test_the_same_window_is_not_pictured_twice() -> None:
    pictures, _ = pictures_of(blank_window())

    pictures()

    assert pictures() is None


def test_a_window_that_changed_is_pictured_again() -> None:
    screen = FakeScreen(blank_window())
    pictures = ScreenPictures(read_screen=window, screen=screen, policy=POLICY, gate=ChangeGate(POLICY),
                              allowed=lambda: True, clock=time.monotonic)
    pictures()

    screen.image = changed_window()

    assert pictures() is not None


def test_a_window_that_may_not_be_pictured_is_not_taken() -> None:
    pictures, screen = pictures_of(blank_window(), allowed=lambda: False)

    assert pictures() is None
    assert screen.captures == 0


def test_a_window_with_no_verified_identity_is_not_pictured() -> None:
    pictures, screen = pictures_of(blank_window(), read=window_with_no_identity)

    assert pictures() is None
    assert screen.captures == 0


def test_a_capture_that_is_not_pillow_is_converted_before_it_is_encoded() -> None:
    pictures, _ = pictures_of(object(), pixels=FakePixels(convert=lambda _raw: blank_window()))

    data = pictures()

    assert data is not None
    assert data.startswith(b"\xff\xd8")


def test_a_capture_the_host_cannot_convert_is_not_pictured(caplog: pytest.LogCaptureFixture) -> None:
    pictures, _ = pictures_of(object(), pixels=FakePixels(convert=lambda _raw: None))

    with caplog.at_level(logging.WARNING):
        data = pictures()

    assert data is None
    assert _warnings(caplog) == [NOT_PICTURED_MESSAGE]


def test_a_host_that_fails_to_convert_the_capture_is_not_pictured(caplog: pytest.LogCaptureFixture) -> None:
    def explode(_raw: object) -> object:
        raise RuntimeError("the display is gone")

    pictures, _ = pictures_of(object(), pixels=FakePixels(convert=explode))

    with caplog.at_level(logging.WARNING):
        data = pictures()

    assert data is None
    assert _warnings(caplog) == [NOT_PICTURED_MESSAGE]


@pytest.mark.parametrize("provider", [ScreenWithoutSafeText, ScreenWithoutCurrent])
def test_a_screen_missing_a_required_capability_is_not_pictured(provider: type[PartialScreen]) -> None:
    pictures = ScreenPictures(read_screen=window, screen=provider(blank_window()), policy=POLICY,
                              gate=ChangeGate(POLICY), allowed=lambda: True, clock=time.monotonic)

    assert pictures() is None


@pytest.mark.parametrize("number", [None, 0])
def test_a_capture_without_a_valid_window_number_is_not_pictured(number: int | None) -> None:
    pictures, screen = pictures_of(blank_window())
    screen.number = number

    assert pictures() is None


def test_the_gate_preview_does_not_record_the_frame() -> None:
    gate = ChangeGate(POLICY)
    gate.decide(_thumbnail(blank_window()))

    assert gate.should_keep(_thumbnail(changed_window())) is True
    assert gate.decide(_thumbnail(blank_window())).should_keep is False


def _thumbnail(image: Image.Image) -> Thumbnail:
    return grayscale_thumbnail(image, 160, 0.0)


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.getMessage() == NOT_PICTURED_MESSAGE]
