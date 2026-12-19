from __future__ import annotations

import sys
import types
from dataclasses import dataclass

import pytest

from runtime import pixels

Pixel = tuple[int, int, int, int]


@dataclass(frozen=True)
class FakeBitmap:
    width: int
    height: int
    stride: int
    pixels: bytes


class FakeQuartz(types.ModuleType):
    def __init__(self) -> None:
        super().__init__("Quartz")
        self.provider_requests: list[FakeBitmap] = []

    def CGImageGetWidth(self, image: FakeBitmap) -> int:
        return image.width

    def CGImageGetHeight(self, image: FakeBitmap) -> int:
        return image.height

    def CGImageGetBytesPerRow(self, image: FakeBitmap) -> int:
        return image.stride

    def CGImageGetDataProvider(self, image: FakeBitmap) -> FakeBitmap:
        self.provider_requests.append(image)
        return image

    def CGDataProviderCopyData(self, provider: FakeBitmap) -> bytes:
        return provider.pixels


@pytest.fixture
def fake_quartz(monkeypatch: pytest.MonkeyPatch) -> FakeQuartz:
    fake = FakeQuartz()
    monkeypatch.setitem(sys.modules, "Quartz", fake)
    return fake


def encode_bgrx_rows(rows: list[list[Pixel]], stride: int) -> bytes:
    encoded = bytearray()
    for row in rows:
        line = bytearray()
        for blue, green, red, x_byte in row:
            line.extend((blue, green, red, x_byte))
        line.extend(b"\xee" * (stride - len(line)))
        encoded.extend(line)
    return bytes(encoded)


def test_decoding_preserves_bgr_channel_order() -> None:
    source = encode_bgrx_rows([[(11, 22, 33, 255), (44, 55, 66, 255)]], 8)

    picture = pixels.decode_rgb_image(source, (2, 1), 8)

    assert picture.mode == "RGB"
    assert picture.getbands() == ("R", "G", "B")
    assert picture.tobytes() == bytes((33, 22, 11, 66, 55, 44))


def test_decoding_discards_the_x_byte() -> None:
    source = encode_bgrx_rows([[(1, 2, 3, 0), (4, 5, 6, 17), (7, 8, 9, 128), (10, 11, 12, 255)]], 16)

    picture = pixels.decode_rgb_image(source, (4, 1), 16)

    assert picture.tobytes() == bytes((3, 2, 1, 6, 5, 4, 9, 8, 7, 12, 11, 10))


def test_decoding_skips_row_padding_bytes() -> None:
    rows = [[(10, 20, 30, 40), (50, 60, 70, 80)], [(1, 2, 3, 4), (5, 6, 7, 8)]]
    source = encode_bgrx_rows(rows, 12)

    picture = pixels.decode_rgb_image(source, (2, 2), 12)

    assert picture.tobytes() == bytes((30, 20, 10, 70, 60, 50, 3, 2, 1, 7, 6, 5))


def test_decoding_keeps_multiple_rows_in_order() -> None:
    rows = [
        [(1, 2, 3, 4), (5, 6, 7, 8)],
        [(9, 10, 11, 12), (13, 14, 15, 16)],
        [(17, 18, 19, 20), (21, 22, 23, 24)],
    ]
    source = encode_bgrx_rows(rows, 8)

    picture = pixels.decode_rgb_image(source, (2, 3), 8)

    assert picture.tobytes() == bytes((
        3, 2, 1, 7, 6, 5,
        11, 10, 9, 15, 14, 13,
        19, 18, 17, 23, 22, 21,
    ))


@pytest.mark.parametrize(("width", "height"), [(1, 1), (1, 5), (3, 3), (5, 3), (7, 1)])
def test_decoding_accepts_odd_widths_and_heights(width: int, height: int) -> None:
    rows = [[(index, index + 1, index + 2, 255) for index in range(row * width, (row + 1) * width)]
            for row in range(height)]
    source = encode_bgrx_rows(rows, width * 4)
    expected = bytes(value for row in rows for blue, green, red, _ in row for value in (red, green, blue))

    picture = pixels.decode_rgb_image(source, (width, height), width * 4)

    assert picture.mode == "RGB"
    assert picture.size == (width, height)
    assert picture.tobytes() == expected


def test_as_rgb_image_reads_quartz_rows_as_rgb_without_an_rgbx_picture(fake_quartz: FakeQuartz) -> None:
    source = encode_bgrx_rows([[(1, 2, 3, 4), (5, 6, 7, 8)], [(9, 10, 11, 12), (13, 14, 15, 16)]], 12)
    bitmap = FakeBitmap(width=2, height=2, stride=12, pixels=source)

    picture = pixels.as_rgb_image(bitmap)

    assert fake_quartz.provider_requests == [bitmap]
    assert picture.mode == "RGB"
    assert picture.size == (2, 2)
    assert picture.tobytes() == bytes((3, 2, 1, 7, 6, 5, 11, 10, 9, 15, 14, 13))
