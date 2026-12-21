from __future__ import annotations

from runtime.host import crop


class FakeGraphics:
    def __init__(self, width: int) -> None:
        self.width = width
        self.requests: list[tuple[object, tuple[float, float, float, float]]] = []

    def image_width(self, image: object) -> int:
        return self.width

    def crop_image(self, image: object, region: tuple[float, float, float, float]) -> object:
        self.requests.append((image, region))
        return ("cropped", region)


def test_retina_crop_scales_global_points_to_pixels() -> None:
    image = object()
    graphics = FakeGraphics(400)

    cropped = crop.crop_in_points(image, [0.0, 0.0, 200.0, 100.0], [20.0, 10.0, 50.0, 25.0], graphics=graphics)

    assert cropped is not None
    assert cropped.frame == [20.0, 10.0, 50.0, 25.0]
    assert cropped.region == (40.0, 20.0, 100.0, 50.0)
    assert graphics.requests == [(image, (40.0, 20.0, 100.0, 50.0))]
    assert cropped.image == ("cropped", (40.0, 20.0, 100.0, 50.0))


def test_negative_window_offset_is_removed_before_scaling() -> None:
    image = object()
    graphics = FakeGraphics(400)

    cropped = crop.crop_in_points(image, [-100.0, -50.0, 200.0, 100.0],
                                  [-50.0, -30.0, 40.0, 20.0], graphics=graphics)

    assert cropped is not None
    assert cropped.frame == [-50.0, -30.0, 40.0, 20.0]
    assert cropped.region == (100.0, 40.0, 80.0, 40.0)
    assert graphics.requests == [(image, (100.0, 40.0, 80.0, 40.0))]


def test_frame_reaching_past_the_window_is_clipped_to_the_window() -> None:
    image = object()
    graphics = FakeGraphics(400)

    cropped = crop.crop_in_points(image, [100.0, 50.0, 200.0, 100.0],
                                  [250.0, 120.0, 100.0, 100.0], graphics=graphics)

    assert cropped is not None
    assert cropped.frame == [250.0, 120.0, 50.0, 30.0]
    assert cropped.region == (300.0, 140.0, 100.0, 60.0)
    assert graphics.requests == [(image, (300.0, 140.0, 100.0, 60.0))]


def test_frame_starting_before_the_window_is_clipped_to_the_window() -> None:
    image = object()
    graphics = FakeGraphics(400)

    cropped = crop.crop_in_points(image, [100.0, 50.0, 200.0, 100.0],
                                  [50.0, 20.0, 100.0, 60.0], graphics=graphics)

    assert cropped is not None
    assert cropped.frame == [100.0, 50.0, 50.0, 30.0]
    assert cropped.region == (0.0, 0.0, 100.0, 60.0)
    assert graphics.requests == [(image, (0.0, 0.0, 100.0, 60.0))]


def test_invalid_frames_are_rejected_without_cropping() -> None:
    window = [0.0, 0.0, 200.0, 100.0]
    invalid_frames = [
        [10.0, 10.0, 0.0, 10.0],
        [10.0, 10.0, -10.0, 10.0],
        [10.0, 10.0, 10.0, -10.0],
        [float("nan"), 10.0, 10.0, 10.0],
        [10.0, float("inf"), 10.0, 10.0],
        [10.0, 10.0, 10.0],
        [10.0, 10.0, 10.0, 10.0, 10.0],
        [500.0, 500.0, 10.0, 10.0],
        [200.0, 0.0, 10.0, 10.0],
    ]

    for frame in invalid_frames:
        graphics = FakeGraphics(400)

        assert crop.crop_in_points(object(), window, frame, graphics=graphics) is None
        assert graphics.requests == []


def test_invalid_window_frames_are_rejected_without_cropping() -> None:
    invalid_windows = [
        [0.0, 0.0, 0.0, 100.0],
        [0.0, 0.0, -10.0, 100.0],
        [0.0, 0.0, float("nan"), 100.0],
        [0.0, 0.0, 100.0, float("inf")],
    ]

    for window in invalid_windows:
        graphics = FakeGraphics(400)

        assert crop.crop_in_points(object(), window, [0.0, 0.0, 10.0, 10.0], graphics=graphics) is None
        assert graphics.requests == []


def test_missing_image_is_rejected_without_cropping() -> None:
    graphics = FakeGraphics(400)

    assert crop.crop_in_points(None, [0.0, 0.0, 200.0, 100.0], [0.0, 0.0, 10.0, 10.0],
                               graphics=graphics) is None
    assert graphics.requests == []


def test_invalid_image_width_is_rejected_without_cropping() -> None:
    for width in (0, -1, float("nan")):
        graphics = FakeGraphics(width)

        assert crop.crop_in_points(object(), [0.0, 0.0, 200.0, 100.0], [0.0, 0.0, 10.0, 10.0],
                                   graphics=graphics) is None
        assert graphics.requests == []


def test_surface_frames_extending_outside_the_window_are_still_rejected() -> None:
    from runtime import surfacewords

    assert surfacewords.drawn(7, [50.0, 50.0, 100.0, 100.0],
                              grab=lambda pid: (object(), [0.0, 0.0, 100.0, 100.0]),
                              read=lambda *args, **kwargs: [], allowed=lambda: True) == []


class FailingGraphics(FakeGraphics):
    def crop_image(self, image: object, region: tuple[float, float, float, float]) -> object:
        raise RuntimeError("crop failed")


def test_pixel_crop_uses_pixel_coordinates_directly() -> None:
    image = object()
    graphics = FakeGraphics(400)

    cropped = crop.crop_pixels(image, (10, 20, 50, 60), graphics=graphics)

    assert cropped == ("cropped", (10.0, 20.0, 40.0, 40.0))
    assert graphics.requests == [(image, (10.0, 20.0, 40.0, 40.0))]


def test_pixel_crop_rejects_malformed_boxes_without_cropping() -> None:
    for box in ((10, 20, 10, 60), (-1, 0, 10, 10), (0, 0, 10.5, 10), (0, 0, 10), (True, 0, 10, 10)):
        graphics = FakeGraphics(400)

        assert crop.crop_pixels(object(), box, graphics=graphics) is None
        assert graphics.requests == []


def test_pixel_crop_returns_none_when_graphics_fails() -> None:
    graphics = FailingGraphics(400)

    assert crop.crop_pixels(object(), (0, 0, 10, 10), graphics=graphics) is None
