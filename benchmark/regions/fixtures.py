from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from benchmark import frames, retina
from benchmark.vision_scene import Scene

from .geometry import Band

CHANGE_NEW = "new"
CHANGE_OLD = "old"
CHANGE_DELETE = "delete"

_CHANGE_KINDS = (CHANGE_NEW, CHANGE_OLD, CHANGE_DELETE)
_NEUTRAL_LABELS = ("Button", "Label", "Option", "Field", "Panel", "Status", "Entry", "Title")
_BAND_PADDING_IN_POINTS = 16.0
_BAND_PADDING_BOTH_SIDES_IN_POINTS = 2 * _BAND_PADDING_IN_POINTS
_ERASE_MARGIN_IN_PIXELS = 1


@dataclass(frozen=True)
class Change:
    index: int
    kind: str
    old_text: str
    new_text: str | None


def change_for(scene: Scene, index: int) -> Change:
    """Return the change for one step of the deterministic pairing cycle."""
    label_index = index % len(scene.labels)
    kind = _CHANGE_KINDS[index % len(_CHANGE_KINDS)]
    old_text = scene.labels[label_index].text

    if kind == CHANGE_DELETE:
        return Change(label_index, kind, old_text, None)

    if kind == CHANGE_OLD:
        return Change(label_index, kind, old_text, old_text)

    new_text = _NEUTRAL_LABELS[index % len(_NEUTRAL_LABELS)]

    return Change(label_index, kind, old_text, new_text)


def render_change_picture(base_two_x: Image.Image, scale: int, change: Change) -> Image.Image:
    """Return the synthetic window picture with one control changed."""
    picture = base_two_x.copy()

    if change.kind == CHANGE_DELETE:
        _erase_control(picture, change.index)
    elif change.kind == CHANGE_NEW and change.new_text is not None:
        _draw_replacement(picture, change.index, change.new_text)

    if scale == retina.SCALE:
        return picture

    return _resized_picture(picture, scale)


def band_for(scene: Scene, change: Change) -> Band:
    """Return the padded band around the changed control in points and pixels."""
    left, top, width, height = _band_box_in_points(change.index)
    scale = scene.scale
    right = left + width
    bottom = top + height
    pixels = (
        round(left * scale),
        round(top * scale),
        round(right * scale),
        round(bottom * scale),
    )
    origin_x, origin_y = scene.frame[0], scene.frame[1]

    return Band(origin_x + left, origin_y + top, width, height, pixels, scale)


def _control_top_in_points(index: int) -> float:
    return retina.CONTROL_FIRST_TOP_IN_POINTS + index * retina.CONTROL_ROW_STEP_IN_POINTS


def _control_box_in_pixels(index: int) -> tuple[float, float, float, float]:
    left = retina.CONTROL_LEFT_IN_POINTS * retina.SCALE
    top = _control_top_in_points(index) * retina.SCALE
    right = left + retina.CONTROL_WIDTH_IN_POINTS * retina.SCALE
    bottom = top + retina.CONTROL_HEIGHT_IN_POINTS * retina.SCALE

    return left, top, right, bottom


def _erase_control(picture: Image.Image, index: int) -> None:
    left, top, right, bottom = _control_box_in_pixels(index)
    margin = _ERASE_MARGIN_IN_PIXELS
    box = [left - margin, top - margin, right + margin, bottom + margin]
    background = retina.PALETTES[retina.LIGHT_CONTRAST].background
    ImageDraw.Draw(picture).rectangle(box, fill=background)


def _draw_replacement(picture: Image.Image, index: int, text: str) -> None:
    palette = retina.PALETTES[retina.LIGHT_CONTRAST]
    font = ImageFont.truetype(retina.FONT_PATH, retina.FONT_SIZE_IN_POINTS * retina.SCALE)
    style = retina.ControlStyle(font, palette, _control_top_in_points(index))
    retina._draw_control(ImageDraw.Draw(picture), text, style)


def _resized_picture(picture: Image.Image, scale: int) -> Image.Image:
    size = (frames.WINDOW_WIDTH_IN_POINTS * scale, frames.WINDOW_HEIGHT_IN_POINTS * scale)

    return picture.resize(size, Image.Resampling.LANCZOS)


def _band_box_in_points(index: int) -> tuple[float, float, float, float]:
    left = retina.CONTROL_LEFT_IN_POINTS - _BAND_PADDING_IN_POINTS
    top = _control_top_in_points(index) - _BAND_PADDING_IN_POINTS
    width = retina.CONTROL_WIDTH_IN_POINTS + _BAND_PADDING_BOTH_SIDES_IN_POINTS
    height = retina.CONTROL_HEIGHT_IN_POINTS + _BAND_PADDING_BOTH_SIDES_IN_POINTS

    return left, top, width, height
