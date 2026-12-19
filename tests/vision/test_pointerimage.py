from types import SimpleNamespace

import pytest

from runtime import pointerimage, vision
from runtime.axtree import Snapshot


class FakePicture:
    def __init__(self, size):
        self.size = size
        self.resize_calls = []

    def resize(self, size):
        self.resize_calls.append(size)
        return FakePicture(size)


class InjectedPicture:
    def __init__(self, size):
        self.size = size


class InvalidResizePicture:
    size = (800, 600)

    def resize(self, size):
        return SimpleNamespace(size=(0, 100))


def test_target_size_floors_window_points_and_keeps_at_least_one():
    assert pointerimage.target_size([10.0, 20.0, 400.9, 300.7]) == (400, 300)
    assert pointerimage.target_size([0.0, 0.0, 0.5, 0.2]) == (1, 1)


def test_a_core_graphics_window_is_converted_at_point_size_through_the_injected_converter():
    image = object()
    frame = [10.0, 20.0, 400.9, 300.0]
    converted = FakePicture((400, 300))
    calls = []

    def convert(received_image, received_frame, received_size):
        calls.append((received_image, received_frame, received_size))
        return converted

    picture = pointerimage.at_points(image, frame, convert=convert)

    assert picture is converted
    assert calls == [(image, frame, (400, 300))]


def test_a_picture_already_at_point_size_is_not_resized():
    picture = FakePicture((400, 300))

    found = pointerimage.at_points(picture, [0.0, 0.0, 400.0, 300.0])

    assert found is picture
    assert picture.resize_calls == []


def test_a_picture_of_another_size_is_resized_to_the_window_points():
    picture = FakePicture((800, 600))

    found = pointerimage.at_points(picture, [0.0, 0.0, 400.0, 300.0])

    assert found is not picture
    assert found.size == (400, 300)
    assert picture.resize_calls == [(400, 300)]


def test_an_injected_picture_without_resize_is_kept_as_it_is():
    picture = InjectedPicture((992, 576))

    found = pointerimage.at_points(picture, [100.0, 50.0, 1200.0, 700.0])

    assert found is picture


def test_a_missing_image_fails_closed_without_converting():
    def convert(*args):
        raise AssertionError("no conversion without an image")

    assert pointerimage.at_points(None, [0.0, 0.0, 400.0, 300.0], convert=convert) is None


@pytest.mark.parametrize("frame", [None, [0.0, 0.0, 0.0, 300.0], [0.0, 0.0, 400.0],
                                  [float("nan"), 0.0, 400.0, 300.0], [0.0, 0.0, 400.0]])
def test_an_invalid_window_frame_fails_closed_without_converting(frame):
    def convert(*args):
        raise AssertionError("no conversion for an unusable frame")

    assert pointerimage.at_points(object(), frame, convert=convert) is None


def test_a_converter_that_returns_no_picture_fails_closed():
    assert pointerimage.at_points(object(), [0.0, 0.0, 400.0, 300.0], convert=lambda *args: None) is None


@pytest.mark.parametrize("size", [None, (), (400,), (0, 300), (-1, 300), (400.0, 300), (True, 300)])
def test_a_converted_picture_with_an_invalid_size_fails_closed(size):
    converted = SimpleNamespace(size=size)

    assert pointerimage.at_points(object(), [0.0, 0.0, 400.0, 300.0],
                                  convert=lambda *args: converted) is None


def test_a_resize_that_returns_an_invalid_picture_fails_closed():
    picture = InvalidResizePicture()

    assert pointerimage.at_points(picture, [0.0, 0.0, 400.0, 300.0]) is None


def test_a_large_picture_is_fitted_to_the_pointer_side_keeping_proportions():
    picture = FakePicture((2000, 1000))

    found = pointerimage.fit_to_side(picture, 1024)

    assert found.size == (1024, 512)


def test_a_picture_inside_the_pointer_side_is_not_resized():
    picture = FakePicture((500, 300))

    assert pointerimage.fit_to_side(picture, 1024) is picture
    assert picture.resize_calls == []


def test_point_at_uses_the_prepared_picture_and_keeps_the_screen_coordinates():
    snapshot = Snapshot(app={"pid": 7}, elements=[])
    image = object()
    frame = [100.0, 50.0, 1200.0, 700.0]
    converted = FakePicture((1200, 700))
    calls = []

    def prepare(received_image, received_frame):
        calls.append((received_image, received_frame))
        return pointerimage.at_points(received_image, received_frame, convert=lambda *args: converted)

    element = vision.point_at(snapshot, object(), "tocá el tacho", grab=lambda pid: (image, frame),
                              locate=lambda picture, target: ((181.0, 47.0), (992.0, 576.0)),
                              nameless=lambda reader, pid, x, y: True, allowed=lambda: True, prepare=prepare)

    x = 100 + 181 / 992 * 1200
    y = 50 + 47 / 576 * 700
    assert calls == [(image, frame)]
    assert element is not None
    assert element.frame == [round(x - 12, 1), round(y - 12, 1), 24.0, 24.0]


def test_point_at_does_not_ask_the_model_when_the_picture_cannot_be_prepared():
    snapshot = Snapshot(app={"pid": 7}, elements=[])

    def locate(*args):
        raise AssertionError("no model call without a picture")

    element = vision.point_at(snapshot, object(), "tocá el tacho",
                              grab=lambda pid: (object(), [100.0, 50.0, 1200.0, 700.0]),
                              locate=locate, nameless=lambda *args: True, allowed=lambda: True,
                              prepare=lambda image, frame: None)

    assert element is None
