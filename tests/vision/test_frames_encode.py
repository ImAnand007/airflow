from __future__ import annotations

import io

import pytest
from PIL import Image

from runtime.frames.encode import (
    DEFAULT_THUMBNAIL_LONGEST_EDGE,
    encode_frame,
    grayscale_thumbnail,
    signature_of,
)
from runtime.frames.schema import FramePolicy, Thumbnail

WIDE_IMAGE = (3024, 1964)
POINT_WINDOW = (1512, 982)
LONGEST_EDGE = 1024
THUMBNAIL_EDGE = 160


def policy(longest_edge_in_pixels: int = LONGEST_EDGE) -> FramePolicy:
    return FramePolicy(longest_edge_in_pixels=longest_edge_in_pixels, jpeg_quality=70,
                       change_threshold=2.0, heartbeat_in_seconds=2.5)


def thumbnail_of(image: Image.Image) -> Thumbnail:
    return grayscale_thumbnail(image, THUMBNAIL_EDGE, 0.0)


def flat(size: tuple[int, int]) -> Image.Image:
    return Image.new("RGB", size, (90, 90, 90))


def test_a_wide_image_is_downscaled_to_the_longest_edge() -> None:
    image = flat(WIDE_IMAGE)

    frame = encode_frame(image, policy(), thumbnail_of(image))

    assert max(frame.width, frame.height) == LONGEST_EDGE
    assert frame.height == round(WIDE_IMAGE[1] * LONGEST_EDGE / WIDE_IMAGE[0])
    assert frame.scale == pytest.approx(LONGEST_EDGE / WIDE_IMAGE[0])


def test_a_small_image_is_not_enlarged() -> None:
    image = flat((200, 100))

    frame = encode_frame(image, policy(), thumbnail_of(image))

    assert (frame.width, frame.height) == (200, 100)
    assert frame.scale == 1.0


def test_a_picture_point_round_trips_to_a_window_point_within_one_point() -> None:
    image = flat(POINT_WINDOW)
    frame = encode_frame(image, policy(), thumbnail_of(image))

    for window_point in [(0.0, 0.0), (700.5, 400.25), (float(POINT_WINDOW[0]), float(POINT_WINDOW[1]))]:
        back = frame.window_point(frame.picture_point(window_point))
        assert abs(back[0] - window_point[0]) <= 1.0
        assert abs(back[1] - window_point[1]) <= 1.0


def test_the_picture_corner_names_the_window_corner() -> None:
    image = flat(POINT_WINDOW)
    frame = encode_frame(image, policy(), thumbnail_of(image))

    picture_corner = frame.picture_point((float(POINT_WINDOW[0]), float(POINT_WINDOW[1])))

    assert abs(picture_corner[0] - frame.width) <= 1.0
    assert abs(picture_corner[1] - frame.height) <= 1.0


def test_the_encoded_bytes_are_a_jpeg_of_the_picture_size() -> None:
    image = flat(POINT_WINDOW)

    frame = encode_frame(image, policy(), thumbnail_of(image))
    decoded = Image.open(io.BytesIO(frame.jpeg))

    assert decoded.format == "JPEG"
    assert decoded.size == (frame.width, frame.height)


def test_the_thumbnail_keeps_the_longest_edge_and_the_ratio() -> None:
    image = flat(WIDE_IMAGE)

    thumbnail = thumbnail_of(image)

    assert max(thumbnail.size) == THUMBNAIL_EDGE
    assert thumbnail.size == (THUMBNAIL_EDGE, round(WIDE_IMAGE[1] * THUMBNAIL_EDGE / WIDE_IMAGE[0]))
    assert len(thumbnail.pixels) == thumbnail.size[0] * thumbnail.size[1]
    assert thumbnail.scale == pytest.approx(THUMBNAIL_EDGE / WIDE_IMAGE[0])


def test_a_thumbnail_box_maps_back_to_captured_pixels() -> None:
    image = flat((3024, 1512))
    thumbnail = thumbnail_of(image)

    source = thumbnail.source_box((0, 0, thumbnail.size[0], thumbnail.size[1]))

    assert source == (0, 0, 3024, 1512)


def test_the_content_signature_follows_the_pixels() -> None:
    assert signature_of(b"same") == signature_of(b"same")
    assert signature_of(b"one") != signature_of(b"other")


def test_the_frame_signature_is_its_thumbnail_signature() -> None:
    image = flat(POINT_WINDOW)
    thumbnail = thumbnail_of(image)

    frame = encode_frame(image, policy(), thumbnail)

    assert frame.signature == thumbnail.signature


def test_the_frame_keeps_the_capture_moment() -> None:
    image = flat(POINT_WINDOW)
    thumbnail = grayscale_thumbnail(image, THUMBNAIL_EDGE, 12.5)

    frame = encode_frame(image, policy(), thumbnail)

    assert frame.captured_at == 12.5
