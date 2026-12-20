"""The capture watch warns the client once when the screen cannot be captured."""
from __future__ import annotations

from PIL import Image

from runtime import captureprobe

FRAME = [0.0, 0.0, 60.0, 60.0]


class Reader:
    def front(self) -> dict[str, int]:
        return {"pid": 3}


class FakePixels:
    def __init__(self, image: object | None = None, available: bool = True) -> None:
        self.image = image
        self.is_available = available

    def available(self) -> bool:
        return self.is_available

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return 1, list(FRAME)

    def grab(self, pid: int) -> tuple[object | None, list[float]]:
        return self.image, FRAME

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        return image


def content() -> Image.Image:
    picture = Image.new("RGB", (60, 60), (255, 255, 255))
    picture.paste((10, 20, 30), (0, 0, 30, 30))
    return picture


def make_watch(pixels: FakePixels, language: str, messages: list[str]) -> captureprobe.Watch:
    return captureprobe.Watch(pixels, captureprobe.WatchSettings(Reader(), language, messages.append))


def test_a_denied_capture_warns_the_client_in_its_language() -> None:
    messages: list[str] = []

    make_watch(FakePixels(available=False), "es", messages).check()

    assert messages == [captureprobe.warning_message("es", captureprobe.Result.PERMISSION_DENIED)]


def test_a_good_capture_is_silent() -> None:
    messages: list[str] = []

    make_watch(FakePixels(image=content()), "en", messages).check()

    assert messages == []


def test_the_same_warning_is_not_repeated() -> None:
    messages: list[str] = []
    checking = make_watch(FakePixels(available=False), "en", messages)

    checking.check()
    checking.monitor.last_run_at = None
    checking.check()

    assert len(messages) == 1
