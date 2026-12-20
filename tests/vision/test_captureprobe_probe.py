"""The capture self-test: whether the front window can really be captured, from a fake host.

Every image is built in memory; no screen is captured.
"""
from __future__ import annotations

from PIL import Image

from runtime import captureprobe

FRAME = [0.0, 0.0, 60.0, 60.0]
FRONT = {"pid": 42}


class FakePixels:
    def __init__(self, image: object | None = None, frame: object = FRAME, available: bool = True,
                 has_window: bool = True, picture_error: Exception | None = None) -> None:
        self.image = image
        self.frame = frame
        self.is_available = available
        self.has_window = has_window
        self.picture_error = picture_error
        self.grab_calls = 0

    def available(self) -> bool:
        return self.is_available

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        return (1, list(FRAME)) if self.has_window else None

    def grab(self, pid: int) -> tuple[object | None, object]:
        self.grab_calls += 1
        return self.image, self.frame

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        if self.picture_error is not None:
            raise self.picture_error
        return self.image


def uniform() -> Image.Image:
    return Image.new("RGB", (60, 60), (12, 34, 56))


def varied() -> Image.Image:
    picture = Image.new("RGB", (60, 60), (255, 255, 255))
    picture.paste((10, 20, 30), (0, 0, 30, 30))
    return picture


def test_a_denied_permission_is_reported_without_capturing() -> None:
    pixels = FakePixels(image=varied(), available=False)

    checked = captureprobe.probe(pixels, FRONT)

    assert checked.result is captureprobe.Result.PERMISSION_DENIED
    assert pixels.grab_calls == 0


def test_a_missing_front_app_is_reported_as_no_window() -> None:
    assert captureprobe.probe(FakePixels(image=varied()), None).result is captureprobe.Result.NO_WINDOW


def test_a_window_that_cannot_be_found_is_reported_as_no_window() -> None:
    checked = captureprobe.probe(FakePixels(image=varied(), has_window=False), FRONT)

    assert checked.result is captureprobe.Result.NO_WINDOW


def test_a_missing_image_is_reported_as_empty() -> None:
    checked = captureprobe.probe(FakePixels(image=None), FRONT)

    assert checked.result is captureprobe.Result.EMPTY_IMAGE


def test_a_uniform_image_is_reported_as_empty() -> None:
    checked = captureprobe.probe(FakePixels(image=uniform()), FRONT)

    assert checked.result is captureprobe.Result.EMPTY_IMAGE


def test_an_image_with_content_is_reported_as_ok() -> None:
    checked = captureprobe.probe(FakePixels(image=varied()), FRONT)

    assert checked.result is captureprobe.Result.OK
    assert checked.is_ok


def test_a_picture_that_cannot_be_built_is_an_error() -> None:
    pixels = FakePixels(image=varied(), picture_error=RuntimeError("no drawing context"))

    assert captureprobe.probe(pixels, FRONT).result is captureprobe.Result.ERROR


def test_a_picture_without_pixels_is_an_error() -> None:
    assert captureprobe.probe(FakePixels(image=object()), FRONT).result is captureprobe.Result.ERROR


def test_an_invalid_frame_is_an_error() -> None:
    assert captureprobe.probe(FakePixels(image=varied(), frame=None), FRONT).result is captureprobe.Result.ERROR


def test_the_probe_reports_how_long_it_took() -> None:
    checked = captureprobe.probe(FakePixels(image=varied()), FRONT)

    assert isinstance(checked.ms, float) and checked.ms >= 0.0


def test_no_warning_is_shown_when_capture_is_fine() -> None:
    assert captureprobe.warning_message("en", captureprobe.Result.OK) is None


def test_the_warning_comes_from_the_language_pack() -> None:
    spanish = captureprobe.warning_message("es", captureprobe.Result.EMPTY_IMAGE)
    english = captureprobe.warning_message("en", captureprobe.Result.PERMISSION_DENIED)

    assert spanish and "pantalla" in spanish
    assert english and "Screen Recording" in english


def test_an_unknown_pack_falls_back_to_english() -> None:
    fallback = captureprobe.warning_message("zz", captureprobe.Result.ERROR)

    assert fallback == captureprobe.warning_message("en", captureprobe.Result.ERROR)
    assert fallback


def test_a_pack_with_the_warning_speaks_its_own_language() -> None:
    german = captureprobe.warning_message("de", captureprobe.Result.ERROR)

    assert german
    assert german != captureprobe.warning_message("en", captureprobe.Result.ERROR)
