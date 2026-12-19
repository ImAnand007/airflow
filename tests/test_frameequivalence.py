from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image

from runtime import look


def generated_picture(width: int, height: int, mode: str, seed: int) -> Image.Image:
    """Build a deterministic picture with varied channels and alpha."""
    values = bytearray()
    for y in range(height):
        for x in range(width):
            values.extend((
                (x * 5 + y * 3 + seed) % 256,
                (x * 7 + y * 11 + seed * 2) % 256,
                (x * 13 + y * 17 + seed * 3) % 256,
            ))
            if mode == "RGBA":
                values.append((x * 3 + y * 5 + seed) % 256)

    return Image.frombytes(mode, (width, height), bytes(values))


def reference_part(whole: Image.Image, window_frame: list[float], shown_frame: list[float]) -> Image.Image:
    """The original crop-and-resize result this module must keep byte for byte."""
    scale = whole.width / window_frame[2]
    x, y, width, height = shown_frame
    left, top = (x - window_frame[0]) * scale, (y - window_frame[1]) * scale
    part = whole.crop((round(left), round(top), round(left + width * scale), round(top + height * scale)))
    part = part.resize((round(width), round(height)), Image.LANCZOS)
    return part if part.mode == "RGB" else part.convert("RGB")


class RecordingPicture:
    def __init__(self, image: Image.Image) -> None:
        self.image = image
        self.width = image.width
        self.height = image.height
        self.mode = image.mode
        self.crop_calls = 0
        self.boxes: list[tuple[int, int, int, int] | None] = []

    def crop(self, box: tuple[int, int, int, int]) -> Image.Image:
        self.crop_calls += 1
        return self.image.crop(box)

    def resize(self, size: tuple[int, int], resample: int,
               box: tuple[int, int, int, int] | None = None) -> Image.Image:
        self.boxes.append(box)
        if box is None:
            return self.image.resize(size, resample)

        return self.image.resize(size, resample, box=box)


@pytest.mark.parametrize("scale", [1, 2])
@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_a_full_frame_matches_the_reference_with_a_nonzero_origin(scale: int, mode: str) -> None:
    window_frame = [120.0, -45.0, 160.0, 120.0]
    whole = generated_picture(160 * scale, 120 * scale, mode, seed=scale)
    shown = SimpleNamespace(frame=list(window_frame))
    expected = reference_part(whole, window_frame, list(window_frame))

    actual = look._part_of_a_pillow_image(whole, window_frame, shown)

    assert actual.mode == expected.mode == "RGB"
    assert actual.size == expected.size
    assert actual.tobytes() == expected.tobytes()


@pytest.mark.parametrize("scale", [1, 2])
def test_a_full_frame_resizes_without_an_intermediate_crop(scale: int) -> None:
    window_frame = [120.0, -45.0, 160.0, 120.0]
    whole = RecordingPicture(generated_picture(160 * scale, 120 * scale, "RGBA", seed=3))
    shown = SimpleNamespace(frame=list(window_frame))

    part = look._part_of_a_pillow_image(whole, window_frame, shown)

    assert part.size == (160, 120) and part.mode == "RGB"
    assert whole.crop_calls == 0
    assert whole.boxes == [(0, 0, 160 * scale, 120 * scale)]


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
@pytest.mark.parametrize("shown_frame", [
    [133.4, -16.2, 111.5, 77.3],
    [-10.3, -60.4, 120.0, 90.0],
    [220.25, 55.75, 120.0, 100.0],
])
def test_a_surface_crop_matches_the_reference_at_fractional_and_outside_edges(
        mode: str, shown_frame: list[float]) -> None:
    window_frame = [120.0, -45.0, 160.0, 120.0]
    whole = generated_picture(320, 240, mode, seed=5)
    shown = SimpleNamespace(frame=shown_frame)
    expected = reference_part(whole, window_frame, shown_frame)

    actual = look._part_of_a_pillow_image(whole, window_frame, shown)

    assert actual.mode == expected.mode == "RGB"
    assert actual.size == expected.size
    assert actual.tobytes() == expected.tobytes()


def test_a_surface_crop_keeps_the_intermediate_crop() -> None:
    window_frame = [120.0, -45.0, 160.0, 120.0]
    whole = RecordingPicture(generated_picture(320, 240, "RGBA", seed=7))
    shown = SimpleNamespace(frame=[133.4, -16.2, 111.5, 77.3])

    result = look._part_of_a_pillow_image(whole, window_frame, shown)

    assert whole.crop_calls == 1
    assert whole.boxes == []
    assert result.size == (112, 77)


@pytest.mark.parametrize("scale", [1, 2])
@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_preparing_a_picture_never_modifies_its_source(scale: int, mode: str) -> None:
    window_frame = [120.0, -45.0, 160.0, 120.0]
    whole = generated_picture(160 * scale, 120 * scale, mode, seed=9)
    before = whole.tobytes()
    shown = SimpleNamespace(frame=list(window_frame))

    actual = look._part_of_a_pillow_image(whole, window_frame, shown)

    assert actual is not whole
    assert whole.mode == mode
    assert whole.size == (160 * scale, 120 * scale)
    assert whole.tobytes() == before
