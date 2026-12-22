import pytest

from runtime.pixels import grab_window


class Graphics:
    CGRectNull = object()
    kCGWindowListOptionIncludingWindow = 8
    kCGWindowImageBoundsIgnoreFraming = 1
    kCGWindowImageBestResolution = 4

    def __init__(self) -> None:
        self.windows: list[int] = []
        self.bounds: list[object] = []
        self.image = object()

    def CGWindowListCreateImage(self, bounds: object, selection: int, number: int, options: int) -> object:
        """Record which window the native capture would read."""
        self.bounds.append(bounds)
        assert selection == self.kCGWindowListOptionIncludingWindow
        self.windows.append(number)

        return self.image

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> tuple[float, float, float, float]:
        """The rectangle as its four numbers."""
        return x, y, width, height


def test_native_capture_includes_only_the_requested_number() -> None:
    graphics = Graphics()

    image = grab_window(7, graphics)

    assert image is graphics.image
    assert graphics.windows == [7] and graphics.bounds == [graphics.CGRectNull]


def test_a_part_of_a_window_is_captured_alone() -> None:
    graphics = Graphics()

    grab_window(7, graphics, [344.0, 723.0, 12.0, 12.0])

    assert graphics.windows == [7] and graphics.bounds == [(344.0, 723.0, 12.0, 12.0)]


@pytest.mark.parametrize("number", [0, -1, True, 2**32])
def test_invalid_window_numbers_never_reach_native_capture(number: int) -> None:
    graphics = Graphics()

    assert grab_window(number, graphics) is None
    assert not graphics.windows
