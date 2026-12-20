from __future__ import annotations

import time
from dataclasses import replace

from PIL import Image, ImageDraw

from runtime.binding import Binding
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
from runtime.picturescreen import Captured
from runtime.realtime.pictures import ScreenPictures
from runtime.snapshot import Element, Snapshot


class FakePixels:
    """The pixel source a capture carries; nothing in this path reads it."""


class FakeScreen:
    """A screen that hands over one verified capture of the window in front."""

    def __init__(self, image: Image.Image) -> None:
        self.image = image
        self.captures = 0

    def is_enabled(self) -> bool:
        """Whether a picture may be taken: the test's consent is not asked here."""
        return True

    def read(self) -> None:
        """Nothing to read: this screen only hands over the capture it was given."""
        return None

    def grab(self, context: object) -> tuple[Image.Image, list[float]]:
        """The capture and its frame, as the look path takes them."""
        return self.image, WINDOW_FRAME

    def capture(self, context: object) -> Captured:
        """The verified capture of the window in front."""
        self.captures += 1
        return Captured(self.image, WINDOW_FRAME, FakePixels())


WINDOW_FRAME = [0.0, 0.0, 200.0, 100.0]
POLICY = replace(policy_for(None), heartbeat_in_seconds=3600.0)


def window() -> Snapshot:
    """A verified read of a window in front: an app, a window and the binding to it."""
    return Snapshot(app={"name": "Fake", "bundle_id": "com.example.fake", "pid": 1},
                    window="Fake window",
                    elements=[Element(id=1, role="AXButton", kind="button", label="Go")],
                    stats={"window": {}}, binding=Binding(window=object()))


def window_with_no_identity() -> Snapshot:
    return Snapshot(app={"name": "Fake", "bundle_id": "com.example.fake", "pid": 1}, window="Fake window")


def blank_window() -> Image.Image:
    return Image.new("RGB", (200, 100), "white")


def changed_window() -> Image.Image:
    image = blank_window()
    ImageDraw.Draw(image).rectangle((10, 10, 40, 40), fill="black")

    return image


def pictures_of(image: Image.Image, read=window, allowed=None) -> tuple[ScreenPictures, FakeScreen]:
    screen = FakeScreen(image)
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
