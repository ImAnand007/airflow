from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from runtime import preferences
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.frames.schema import Thumbnail
from runtime.perception.capture import read_view, view_of
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import Captured
from tests.support.perception import FakePixels, FakeScreen

APP = {"pid": 4, "bundle_id": "org.example.board"}
WINDOW = "Board"
BINDING = Binding("board")
IMAGE = object()
LARGE_FRAME = [100.0, 50.0, 640.0, 320.0]
SMALL_FRAME = [10.0, 20.0, 60.0, 30.0]
BROKEN_FRAMES: tuple[object, ...] = (
    None,
    [0.0, 0.0, 60.0],
    [0.0, 0.0, 60.0, 30.0, 1.0],
    [0.0, 0.0, 0.0, 30.0],
    [0.0, 0.0, 60.0, -1.0],
    [float("nan"), 0.0, 60.0, 30.0],
    [0.0, float("inf"), 60.0, 30.0],
    [1e308, 0.0, 1e308, 30.0],
    [0.0, 0.0, True, 30.0],
)


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


@pytest.fixture
def non_strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})


def captured(
    pixels: FakePixels,
    frame: object = LARGE_FRAME,
    number: object = 7,
) -> Captured:
    return Captured(IMAGE, frame, pixels, number)


def valid_captured(pixels: FakePixels | None = None) -> Captured:
    if pixels is None:
        pixels = FakePixels(fitted=Image.new("RGB", (60, 30), (1, 2, 3)))

    return captured(pixels, SMALL_FRAME)


def window(binding: Binding = BINDING) -> Snapshot:
    return Snapshot(app=dict(APP), window=WINDOW, binding=binding)


def context_for(snapshot: Snapshot | None = None) -> PictureContext:
    context = capture_context(snapshot if snapshot is not None else window())
    assert context is not None

    return context


def test_view_of_builds_a_local_thumbnail_and_copies_the_frame() -> None:
    pixels = FakePixels(fitted=Image.new("RGB", (320, 160), (12, 34, 56)))
    frame = LARGE_FRAME.copy()

    view = view_of(captured(pixels, frame))

    assert view is not None
    assert view.number == 7
    assert view.frame == (100.0, 50.0, 640.0, 320.0)
    assert isinstance(view.frame, tuple)
    assert isinstance(view.thumbnail, Thumbnail)
    assert view.thumbnail.size == (320, 160)
    assert len(view.thumbnail.pixels) == 320 * 160
    assert pixels.fitted_calls == [(IMAGE, frame, (320, 160))]
    assert pixels.points_calls == []

    pixels.fitted_calls[0][1][0] = 999.0
    frame[0] = 888.0
    assert view.frame == (100.0, 50.0, 640.0, 320.0)


@pytest.mark.parametrize(
    ("frame", "expected_size"),
    [
        ([100.0, 50.0, 640.0, 320.0], (320, 160)),
        ([0.0, 0.0, 200.0, 600.0], (107, 320)),
        ([10.0, 20.0, 60.0, 30.0], (60, 30)),
    ],
)
def test_view_of_fits_the_picture_to_320_pixels_without_enlarging(
    frame: list[float],
    expected_size: tuple[int, int],
) -> None:
    pixels = FakePixels(fitted=Image.new("RGB", expected_size, (12, 34, 56)))

    view = view_of(captured(pixels, frame))

    assert view is not None
    assert view.thumbnail.size == expected_size
    assert pixels.fitted_calls == [(IMAGE, frame, expected_size)]
    assert pixels.points_calls == []


@pytest.mark.parametrize("fitted_kind", ["missing", "wrong_size"])
def test_view_of_falls_back_to_the_point_picture_when_the_fitted_one_is_unusable(fitted_kind: str) -> None:
    fitted = None if fitted_kind == "missing" else Image.new("RGB", (40, 40), (1, 2, 3))
    pixels = FakePixels(fitted=fitted, points=Image.new("RGB", (640, 320), (4, 5, 6)))

    view = view_of(captured(pixels, LARGE_FRAME))

    assert view is not None
    assert view.thumbnail.size == (320, 160)
    assert pixels.fitted_calls == [(IMAGE, LARGE_FRAME, (320, 160))]
    assert pixels.points_calls == [(IMAGE, LARGE_FRAME, (640, 320))]


@pytest.mark.parametrize(
    "points",
    [None, object(), SimpleNamespace(size=(0, 30)), SimpleNamespace(size=(61, 30))],
)
def test_view_of_returns_none_when_no_picture_has_the_expected_size(points: object) -> None:
    pixels = FakePixels(points=points)

    assert view_of(captured(pixels, SMALL_FRAME)) is None


def test_view_of_returns_none_when_pointer_conversion_raises() -> None:
    pixels = FakePixels(fitted_error=RuntimeError("no pixels"), points_error=OSError("gone"))

    assert view_of(captured(pixels, SMALL_FRAME)) is None


def test_view_of_returns_none_when_the_thumbnail_cannot_be_made() -> None:
    pixels = FakePixels(fitted=SimpleNamespace(size=(60, 30)))

    assert view_of(captured(pixels, SMALL_FRAME)) is None


@pytest.mark.parametrize("number", [None, 0, -1, True, 7.0, "7"])
def test_view_of_rejects_an_invalid_window_number_without_touching_pixels(number: object) -> None:
    pixels = FakePixels(fitted=Image.new("RGB", (60, 30), (1, 2, 3)))

    assert view_of(captured(pixels, SMALL_FRAME, number)) is None
    assert pixels.fitted_calls == []
    assert pixels.points_calls == []


@pytest.mark.parametrize("frame", BROKEN_FRAMES)
def test_view_of_rejects_invalid_points_without_touching_pixels(frame: object) -> None:
    pixels = FakePixels(fitted=Image.new("RGB", (60, 30), (1, 2, 3)))

    assert view_of(captured(pixels, frame)) is None
    assert pixels.fitted_calls == []
    assert pixels.points_calls == []


def test_read_view_captures_the_original_context_once_when_non_strict(non_strict: None) -> None:
    context = context_for()
    pixels = FakePixels(fitted=Image.new("RGB", (60, 30), (1, 2, 3)))
    screen = FakeScreen(valid_captured(pixels), safe_text=False)

    view = read_view(screen, context)

    assert view is not None
    assert view.thumbnail.size == (60, 30)
    assert screen.capture_calls == [context]
    assert screen.capture_calls[0] is context
    assert screen.read_calls == 0
    assert screen.identity_checks == 0
    assert screen.enabled_checks == 3
    assert screen.safe_text_calls == []


def test_read_view_does_not_capture_without_consent(non_strict: None) -> None:
    screen = FakeScreen(valid_captured(), enabled=False)

    assert read_view(screen, context_for()) is None
    assert screen.capture_calls == []


def test_read_view_rejects_a_view_when_consent_ends_during_capture(non_strict: None) -> None:
    class WithdrawingScreen(FakeScreen):
        def capture(self, context: PictureContext) -> Captured | None:
            self.enabled = False

            return super().capture(context)

    screen = WithdrawingScreen(valid_captured())

    assert read_view(screen, context_for()) is None
    assert len(screen.capture_calls) == 1


@pytest.mark.parametrize("error", [RuntimeError("failed"), OSError("gone")])
def test_read_view_returns_none_when_capture_raises(non_strict: None, error: Exception) -> None:
    screen = FakeScreen(valid_captured(), error=error)

    assert read_view(screen, context_for()) is None


def test_read_view_returns_none_when_capture_is_missing(non_strict: None) -> None:
    screen = FakeScreen(None)

    assert read_view(screen, context_for()) is None
    assert screen.enabled_checks == 1


def test_read_view_returns_none_when_the_capture_is_malformed(non_strict: None) -> None:
    screen = FakeScreen(captured(FakePixels(fitted=Image.new("RGB", (60, 30))), SMALL_FRAME, number=None))

    assert read_view(screen, context_for()) is None


def test_strict_read_view_captures_when_the_fresh_context_still_matches(strict: None) -> None:
    context = context_for()
    pixels = FakePixels(fitted=Image.new("RGB", (60, 30), (1, 2, 3)))
    captured_view = valid_captured(pixels)
    screen = FakeScreen(captured_view, snapshot=window())

    view = read_view(screen, context)

    assert view is not None
    assert screen.read_calls == 2
    assert screen.capture_calls == [context]
    assert screen.enabled_checks == 5
    assert screen.safe_text_calls == [captured_view]


@pytest.mark.parametrize("mode", ["strict", "non_strict"])
def test_read_view_rechecks_consent_after_conversion(request: pytest.FixtureRequest, mode: str) -> None:
    request.getfixturevalue(mode)
    screen = FakeScreen(snapshot=window())
    pixels = FakePixels(fitted=Image.new("RGB", (60, 30)), on_convert=lambda: setattr(screen, "enabled", False))
    screen.captured_result = valid_captured(pixels)

    assert read_view(screen, context_for()) is None
    assert screen.safe_text_calls == []


def test_strict_read_view_rejects_unsafe_text(strict: None) -> None:
    screen = FakeScreen(valid_captured(), snapshot=window(), safe_text=False)

    assert read_view(screen, context_for()) is None
    assert len(screen.safe_text_calls) == 1


def test_strict_read_view_rejects_identity_changed_after_conversion(strict: None) -> None:
    screen = FakeScreen(snapshot=window())
    pixels = FakePixels(
        fitted=Image.new("RGB", (60, 30)),
        on_convert=lambda: setattr(screen, "snapshot", window(Binding("other"))),
    )
    screen.captured_result = valid_captured(pixels)

    assert read_view(screen, context_for()) is None
    assert screen.read_calls == 2


@pytest.mark.parametrize("snapshot", [None, window(Binding("other"))])
def test_strict_read_view_does_not_capture_when_the_fresh_context_changes(
    strict: None, snapshot: Snapshot | None
) -> None:
    screen = FakeScreen(valid_captured(), snapshot=snapshot)

    assert read_view(screen, context_for()) is None
    assert screen.read_calls == 1
    assert screen.capture_calls == []


def test_importing_capture_does_not_load_pillow_or_the_watch() -> None:
    command = [
        sys.executable,
        "-c",
        "import sys; import runtime.perception.capture; "
        "print('PIL' in sys.modules, 'runtime.perception.watch' in sys.modules)",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=True)

    assert completed.stdout.strip() == "False False"
