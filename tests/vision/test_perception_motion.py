from __future__ import annotations

import subprocess
import sys
from dataclasses import replace

import pytest

from runtime.frames.schema import Thumbnail
from runtime.perception import Motion, Region, View

WIDTH = 40
HEIGHT = 20
FRAME = (100.0, 50.0, float(WIDTH), float(HEIGHT))
TARGET = (110.0, 55.0, 10.0, 10.0)
UNTOUCHED = (130.0, 55.0, 5.0, 5.0)
BASELINE = 10
CHANGED = 240
BELOW_THRESHOLD = BASELINE + 11
AT_THRESHOLD = BASELINE + 12


def pixels_with(*changes: tuple[int, int, int]) -> bytes:
    values = bytearray([BASELINE]) * (WIDTH * HEIGHT)
    for x, y, value in changes:
        values[y * WIDTH + x] = value
    return bytes(values)


def thumbnail(
    pixels: bytes | None = None,
    size: tuple[int, int] = (WIDTH, HEIGHT),
    scale: float = 1.0,
) -> Thumbnail:
    width, height = size
    pixel_bytes = pixels if pixels is not None else bytes([BASELINE]) * (width * height)
    return Thumbnail(pixel_bytes, size, scale, "signature", 0.0)


def view(
    number: int = 7,
    frame: tuple[float, float, float, float] = FRAME,
    thumbnail_image: Thumbnail | None = None,
) -> View:
    return View(number, frame, thumbnail_image if thumbnail_image is not None else thumbnail())


def observed(*changes: tuple[int, int, int]) -> View:
    return view(thumbnail_image=thumbnail(pixels_with(*changes)))


BROKEN_VIEWS: tuple[View, ...] = (
    view(frame=(100.0, 50.0, 0.0, 20.0)),
    view(frame=(100.0, 50.0, -1.0, 20.0)),
    view(frame=(100.0, 50.0, float("nan"), 20.0)),
    view(frame=(100.0, 50.0, float("inf"), 20.0)),
    view(frame=(1e308, 50.0, 1e308, 20.0)),
    view(thumbnail_image=Thumbnail(b"short", (WIDTH, HEIGHT), 1.0, "signature", 0.0)),
    view(thumbnail_image=Thumbnail(bytes([10]) * (WIDTH * HEIGHT + 1), (WIDTH, HEIGHT), 1.0, "signature", 0.0)),
    view(thumbnail_image=replace(thumbnail(), scale=float("nan"))),
    view(thumbnail_image=replace(thumbnail(), scale=0.0)),
    view(thumbnail_image=thumbnail(size=(0, HEIGHT))),
)

MALFORMED_REGIONS: tuple[tuple[float, ...], ...] = (
    (110.0, 55.0, float("nan"), 5.0),
    (110.0, 55.0, float("inf"), 5.0),
    (110.0, 55.0, 0.0, 5.0),
    (110.0, 55.0, -1.0, 5.0),
    (110.0, 55.0, 5.0),
)

OUT_OF_VIEW_REGIONS: tuple[Region, ...] = (
    (0.0, 0.0, 10.0, 10.0),
    (150.0, 55.0, 5.0, 5.0),
    (110.0, 80.0, 5.0, 5.0),
    (110.0, 30.0, 5.0, 5.0),
)


def test_initial_view_is_current_without_change() -> None:
    motion = Motion(view())

    assert motion.is_current(())
    assert motion.is_current((TARGET,))
    assert not motion.has_changed()
    assert not motion.is_lost()


def test_eleven_levels_of_difference_are_not_a_meaningful_change() -> None:
    motion = Motion(view())
    motion.observe(observed((12, 7, BELOW_THRESHOLD)))

    assert not motion.has_changed()
    assert motion.is_current((TARGET,))


def test_twelve_levels_of_difference_are_a_meaningful_change() -> None:
    motion = Motion(view())
    motion.observe(observed((12, 7, AT_THRESHOLD)))

    assert motion.has_changed()
    assert not motion.is_current((TARGET,))


def test_transient_change_before_returning_to_initial_remains_changed() -> None:
    motion = Motion(view())
    motion.observe(observed((12, 7, CHANGED)))
    motion.observe(view())

    assert motion.has_changed()
    assert not motion.is_current((TARGET,))
    assert motion.is_current((UNTOUCHED,))


def test_cumulative_changes_in_separate_observations_are_both_remembered() -> None:
    motion = Motion(view())
    motion.observe(observed((12, 7, CHANGED)))
    motion.observe(observed((20, 12, CHANGED)))

    assert not motion.is_current((TARGET,))
    assert not motion.is_current(((120.0, 62.0, 5.0, 5.0),))
    assert motion.is_current((UNTOUCHED,))


def test_empty_regions_check_identity_only_after_a_meaningful_change() -> None:
    motion = Motion(view())
    motion.observe(observed((12, 7, CHANGED)))

    assert motion.has_changed()
    assert motion.is_current(())


def test_motion_outside_the_checked_region_does_not_stale_it() -> None:
    motion = Motion(view())
    motion.observe(observed((30, 7, CHANGED)))

    assert motion.has_changed()
    assert motion.is_current((TARGET,))


def test_motion_on_both_sides_of_a_target_does_not_false_positive() -> None:
    motion = Motion(view())
    motion.observe(observed((5, 7, CHANGED), (35, 7, CHANGED)))

    assert motion.is_current((TARGET,))


def test_motion_between_two_checked_regions_does_not_stale_either() -> None:
    left = (105.0, 55.0, 5.0, 5.0)
    right = (130.0, 55.0, 5.0, 5.0)
    motion = Motion(view())
    motion.observe(observed((25, 7, CHANGED)))

    assert motion.is_current((left, right))


def test_motion_just_outside_a_region_boundary_does_not_stale_it() -> None:
    motion = Motion(view())
    motion.observe(observed((9, 7, CHANGED), (20, 7, CHANGED)))

    assert motion.is_current((TARGET,))


def test_subpixel_region_rounds_outward_to_its_changed_thumbnail_pixel() -> None:
    frame = (0.0, 0.0, 20.0, 10.0)
    pixels = bytearray([BASELINE]) * 50
    pixels[1 * 10 + 5] = CHANGED
    motion = Motion(View(7, frame, thumbnail(size=(10, 5), scale=0.5)))
    motion.observe(View(7, frame, thumbnail(bytes(pixels), (10, 5), 0.5)))

    assert not motion.is_current(((10.1, 2.1, 0.2, 0.2),))


def test_negative_window_origin_maps_global_region_to_its_changed_pixel() -> None:
    frame = (-50.0, -30.0, float(WIDTH), float(HEIGHT))
    motion = Motion(view(frame=frame))
    motion.observe(view(frame=frame, thumbnail_image=thumbnail(pixels_with((5, 5, CHANGED)))))

    assert not motion.is_current(((-45.0, -25.0, 10.0, 10.0),))


def test_region_extending_before_window_origin_clips_to_visible_pixels() -> None:
    motion = Motion(view())
    motion.observe(observed((0, 0, CHANGED)))

    assert not motion.is_current(((95.0, 45.0, 10.0, 10.0),))


def test_partially_clipped_region_stays_current_when_visible_part_is_unchanged() -> None:
    motion = Motion(view())
    motion.observe(observed((30, 15, CHANGED)))

    assert motion.is_current(((95.0, 45.0, 10.0, 10.0),))


@pytest.mark.parametrize("region", OUT_OF_VIEW_REGIONS)
def test_region_completely_outside_the_view_fails(region: Region) -> None:
    motion = Motion(view())

    assert not motion.is_current((region,))


@pytest.mark.parametrize("region", MALFORMED_REGIONS)
def test_malformed_region_fails_closed(region: tuple[float, ...]) -> None:
    motion = Motion(view())

    assert not motion.is_current((region,))


def test_window_number_change_is_lost_permanently() -> None:
    motion = Motion(view())
    motion.observe(view(number=8))
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())
    assert not motion.is_current((TARGET,))


@pytest.mark.parametrize("number", [None, 0, -1, 7.0])
def test_missing_or_invalid_window_number_is_rejected_permanently(number: object) -> None:
    motion = Motion(view())
    motion.observe(View(number, FRAME, thumbnail()))
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


def test_missing_capture_is_lost_permanently() -> None:
    motion = Motion(view())
    motion.observe(None)
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


def test_frame_change_is_lost_permanently() -> None:
    motion = Motion(view())
    motion.observe(view(frame=(101.0, 50.0, float(WIDTH), float(HEIGHT))))
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


def test_thumbnail_size_change_is_lost_permanently() -> None:
    motion = Motion(view())
    motion.observe(view(thumbnail_image=thumbnail(size=(20, 10), scale=0.5)))
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


@pytest.mark.parametrize("broken", BROKEN_VIEWS)
def test_invalid_initial_view_is_lost(broken: View) -> None:
    motion = Motion(broken)
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


@pytest.mark.parametrize("broken", BROKEN_VIEWS)
def test_malformed_observation_is_lost_permanently(broken: View) -> None:
    motion = Motion(view())
    motion.observe(broken)
    motion.observe(view())

    assert motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current(())


def test_changed_signature_and_capture_time_do_not_break_identity() -> None:
    changed = observed((12, 7, CHANGED))
    motion = Motion(view())
    motion.observe(replace(changed, thumbnail=replace(changed.thumbnail, signature="other", captured_at=5.0)))

    assert not motion.is_lost()
    assert motion.has_changed()
    assert not motion.is_current((TARGET,))


def test_importing_perception_does_not_load_pil() -> None:
    command = [sys.executable, "-c", "import sys; import runtime.perception; print('PIL' in sys.modules)"]
    completed = subprocess.run(command, capture_output=True, text=True, check=True)

    assert completed.stdout.strip() == "False"
