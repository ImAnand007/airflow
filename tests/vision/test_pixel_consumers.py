from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import host, pointerimage
from runtime.session import Session

ROOT = Path(__file__).resolve().parent.parent.parent
FORBIDDEN_FRAMEWORKS = ("AppKit", "Quartz", "ApplicationServices", "Foundation", "objc", "Vision", "mlx", "torch")


class FakePicture:
    def __init__(self, size: tuple[int, int]) -> None:
        self.size = size
        self.resize_calls: list[tuple[int, int]] = []

    def resize(self, size: tuple[int, int]) -> FakePicture:
        self.resize_calls.append(size)
        return FakePicture(size)


class FakePixels:
    def __init__(self, picture: object | None = None, labels: list[tuple[str, list[float]]] | None = None) -> None:
        self.picture = picture
        self.labels = labels if labels is not None else []
        self.picture_calls: list[tuple[object, list[float], tuple[int, int]]] = []
        self.recognize_calls: list[bytes] = []

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        self.picture_calls.append((image, frame, size))
        return self.picture

    def recognize_lines(self, encoded: bytes) -> list[tuple[str, list[float]]]:
        self.recognize_calls.append(encoded)
        return self.labels


class FailingPixels:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        raise self.error

    def recognize_lines(self, encoded: bytes) -> list[tuple[str, list[float]]]:
        raise self.error


UNSUPPORTED_HOSTS = (
    object(),
    SimpleNamespace(pixels=object()),
    SimpleNamespace(pixels=FailingPixels(NotImplementedError("unsupported"))),
)


class UnexpectedHost:
    @property
    def pixels(self) -> object:
        raise AssertionError("a ready picture needs no host")


@contextmanager
def scoped_host(fake: object) -> Iterator[object]:
    host.set_host(fake)
    try:
        yield fake
    finally:
        host.set_host(None)


def test_graphics_picture_uses_the_current_host_pixels_with_a_list_frame() -> None:
    image = object()
    converted = FakePicture((400, 300))
    pixels = FakePixels(picture=converted)

    with scoped_host(SimpleNamespace(pixels=pixels)):
        found = pointerimage.graphics_picture(image, (10.0, 20.0, 400.9, 300.0), (400, 300))

    assert found is converted
    assert pixels.picture_calls == [(image, [10.0, 20.0, 400.9, 300.0], (400, 300))]


@pytest.mark.parametrize("unsupported_host", UNSUPPORTED_HOSTS)
def test_graphics_picture_returns_none_when_the_host_has_no_pointer_picture(unsupported_host: object) -> None:
    with scoped_host(unsupported_host):
        found = pointerimage.graphics_picture(object(), [0.0, 0.0, 400.0, 300.0], (400, 300))

    assert found is None


def test_at_points_prepares_missing_pictures_through_the_host() -> None:
    image = object()
    converted = FakePicture((400, 300))
    pixels = FakePixels(picture=converted)
    frame = [10.0, 20.0, 400.9, 300.0]

    with scoped_host(SimpleNamespace(pixels=pixels)):
        found = pointerimage.at_points(image, frame)

    assert found is converted
    assert pixels.picture_calls == [(image, frame, (400, 300))]


def test_a_picture_with_a_size_is_resized_without_asking_the_host() -> None:
    picture = FakePicture((800, 600))

    with scoped_host(UnexpectedHost()):
        found = pointerimage.at_points(picture, [0.0, 0.0, 400.0, 300.0])

    assert found is not picture
    assert found is not None and found.size == (400, 300)
    assert picture.resize_calls == [(400, 300)]


def test_session_recognizes_lines_through_the_current_host_pixels() -> None:
    labels = [("Send", [0.1, 0.2, 0.3, 0.4])]
    pixels = FakePixels(labels=labels)

    with scoped_host(SimpleNamespace(pixels=pixels)):
        found = Session.recognize(b"encoded-image")

    assert found is labels
    assert pixels.recognize_calls == [b"encoded-image"]


@pytest.mark.parametrize("unsupported_host", UNSUPPORTED_HOSTS)
def test_session_recognition_returns_no_lines_when_the_host_cannot_recognize(unsupported_host: object) -> None:
    with scoped_host(unsupported_host):
        labels = Session.recognize(b"encoded-image")

    assert labels == []


def test_session_recognition_fails_closed_when_the_host_denies_screen_access() -> None:
    denied = SimpleNamespace(pixels=FailingPixels(PermissionError("screen access denied")))

    with scoped_host(denied):
        labels = Session.recognize(b"encoded-image")

    assert labels == []


def test_pixel_consumers_import_without_mac_frameworks() -> None:
    script = (
        "import importlib, sys\n"
        "for module in ('runtime.pointerimage', 'runtime.session'):\n"
        "    importlib.import_module(module)\n"
        f"leaked = [name for name in {FORBIDDEN_FRAMEWORKS!r} if name in sys.modules]\n"
        "if leaked:\n"
        "    print(','.join(leaked))\n"
        "    raise SystemExit(1)\n"
    )
    result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()
