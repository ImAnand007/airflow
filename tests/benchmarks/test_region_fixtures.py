from __future__ import annotations

from PIL import Image, ImageDraw

from benchmark import frames, retina
from benchmark.regions.fixtures import (
    CHANGE_DELETE,
    CHANGE_NEW,
    CHANGE_OLD,
    Change,
    band_for,
    change_for,
    render_change_picture,
)
from benchmark.vision_scene import NEGATIVE_ORIGIN, Scene, TruthLabel

CHANGE_KINDS = (CHANGE_NEW, CHANGE_OLD, CHANGE_DELETE)
CYCLE_LENGTH = len(retina.EXPECTED_LABELS) * len(CHANGE_KINDS)
BAND_PADDING_IN_POINTS = 16.0
BAND_PADDING_BOTH_SIDES_IN_POINTS = 2 * BAND_PADDING_IN_POINTS
LABEL_SIZE_IN_POINTS = 10.0
LABEL_FRAME = (NEGATIVE_ORIGIN[0], NEGATIVE_ORIGIN[1], LABEL_SIZE_IN_POINTS, LABEL_SIZE_IN_POINTS)
BASE_CONTROL_MARGIN_IN_PIXELS = 2
ERASE_BOUNDARY_IN_PIXELS = 1
ERASE_OUTSIDE_BOUNDARY_IN_PIXELS = 2
ONE_X_SCALE = 1


def _synthetic_scene(scale: int = retina.SCALE) -> Scene:
    labels = tuple(
        TruthLabel(text, LABEL_FRAME, is_known_in_ax=False) for text in retina.EXPECTED_LABELS
    )
    frame = (
        NEGATIVE_ORIGIN[0],
        NEGATIVE_ORIGIN[1],
        float(frames.WINDOW_WIDTH_IN_POINTS),
        float(frames.WINDOW_HEIGHT_IN_POINTS),
    )

    return Scene(
        name=f"{scale}x",
        scale=scale,
        image=object(),
        frame=frame,
        image_width=frames.WINDOW_WIDTH_IN_POINTS * scale,
        image_height=frames.WINDOW_HEIGHT_IN_POINTS * scale,
        labels=labels,
    )


def _control_box_in_pixels() -> tuple[int, int, int, int]:
    left = int(retina.CONTROL_LEFT_IN_POINTS * retina.SCALE)
    top = int(retina.CONTROL_FIRST_TOP_IN_POINTS * retina.SCALE)
    right = left + int(retina.CONTROL_WIDTH_IN_POINTS * retina.SCALE)
    bottom = top + int(retina.CONTROL_HEIGHT_IN_POINTS * retina.SCALE)

    return left, top, right, bottom


def _synthetic_base() -> Image.Image:
    palette = retina.PALETTES[retina.LIGHT_CONTRAST]
    size = (frames.WINDOW_WIDTH_IN_POINTS * retina.SCALE, frames.WINDOW_HEIGHT_IN_POINTS * retina.SCALE)
    picture = Image.new("RGB", size, palette.background)
    left, top, right, bottom = _control_box_in_pixels()
    margin = BASE_CONTROL_MARGIN_IN_PIXELS
    box = [left - margin, top - margin, right + margin, bottom + margin]
    ImageDraw.Draw(picture).rectangle(box, fill=palette.control_fill)

    return picture


def test_change_for_covers_all_24_label_and_kind_pairings() -> None:
    scene = _synthetic_scene()
    changes = [change_for(scene, index) for index in range(CYCLE_LENGTH)]
    pairings = {(change.index, change.kind) for change in changes}

    assert pairings == {
        (index, kind)
        for index in range(len(retina.EXPECTED_LABELS))
        for kind in CHANGE_KINDS
    }
    assert all(change.old_text == retina.EXPECTED_LABELS[change.index] for change in changes)


def test_change_for_sets_new_text_for_each_edit_kind() -> None:
    scene = _synthetic_scene()
    changes = [change_for(scene, index) for index in range(CYCLE_LENGTH)]
    deleted = [change for change in changes if change.kind == CHANGE_DELETE]
    retained = [change for change in changes if change.kind == CHANGE_OLD]
    replaced = [change for change in changes if change.kind == CHANGE_NEW]

    assert all(change.new_text is None for change in deleted)
    assert all(change.new_text == change.old_text for change in retained)
    assert all(
        change.new_text is not None and change.new_text != change.old_text
        for change in replaced
    )
    assert len({change.new_text for change in replaced}) == len(replaced)


def test_change_for_repeats_after_24_steps_and_is_deterministic() -> None:
    scene = _synthetic_scene()
    first = [change_for(scene, index) for index in range(CYCLE_LENGTH)]
    second = [change_for(scene, index) for index in range(CYCLE_LENGTH)]
    wrapped = [change_for(scene, index + CYCLE_LENGTH) for index in range(CYCLE_LENGTH)]

    assert first == second
    assert first == wrapped


def test_band_for_pads_each_control_by_16_points_at_both_scales() -> None:
    left = retina.CONTROL_LEFT_IN_POINTS - BAND_PADDING_IN_POINTS
    width = retina.CONTROL_WIDTH_IN_POINTS + BAND_PADDING_BOTH_SIDES_IN_POINTS
    height = retina.CONTROL_HEIGHT_IN_POINTS + BAND_PADDING_BOTH_SIDES_IN_POINTS

    for scale in (retina.SCALE, ONE_X_SCALE):
        scene = _synthetic_scene(scale)
        changes = [change_for(scene, index) for index in range(len(retina.EXPECTED_LABELS))]
        for change in changes:
            band = band_for(scene, change)
            top = (
                retina.CONTROL_FIRST_TOP_IN_POINTS
                + change.index * retina.CONTROL_ROW_STEP_IN_POINTS
                - BAND_PADDING_IN_POINTS
            )

            assert (band.left, band.top) == (NEGATIVE_ORIGIN[0] + left, NEGATIVE_ORIGIN[1] + top)
            assert (band.width, band.height) == (width, height)
            assert band.pixels == (
                round(left * scale),
                round(top * scale),
                round((left + width) * scale),
                round((top + height) * scale),
            )
            assert band.scale == scale


def test_render_change_picture_keeps_the_frame_for_an_old_text_edit() -> None:
    base = _synthetic_base()
    text = retina.EXPECTED_LABELS[0]
    change = Change(0, CHANGE_OLD, text, text)

    picture = render_change_picture(base, retina.SCALE, change)

    assert picture is not base
    assert picture.size == base.size
    assert picture.tobytes() == base.tobytes()


def test_render_change_picture_erases_the_control_for_a_delete() -> None:
    base = _synthetic_base()
    palette = retina.PALETTES[retina.LIGHT_CONTRAST]
    change = Change(0, CHANGE_DELETE, retina.EXPECTED_LABELS[0], None)
    left, top, right, bottom = _control_box_in_pixels()

    picture = render_change_picture(base, retina.SCALE, change)

    assert picture.getpixel((left - ERASE_BOUNDARY_IN_PIXELS, top - ERASE_BOUNDARY_IN_PIXELS)) == palette.background
    assert picture.getpixel((right + ERASE_BOUNDARY_IN_PIXELS, bottom + ERASE_BOUNDARY_IN_PIXELS)) == palette.background
    assert picture.getpixel((left - ERASE_OUTSIDE_BOUNDARY_IN_PIXELS, top)) == palette.control_fill
    assert picture.getpixel((right + ERASE_OUTSIDE_BOUNDARY_IN_PIXELS, bottom)) == palette.control_fill


def test_render_change_picture_resizes_when_the_scale_is_one_x() -> None:
    base = _synthetic_base()
    text = retina.EXPECTED_LABELS[0]
    change = Change(0, CHANGE_OLD, text, text)

    picture = render_change_picture(base, ONE_X_SCALE, change)

    assert picture.size == (frames.WINDOW_WIDTH_IN_POINTS, frames.WINDOW_HEIGHT_IN_POINTS)
