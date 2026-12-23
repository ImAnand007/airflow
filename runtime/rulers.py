from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image, ImageDraw

GRID_EVERY_IN_POINTS = 50
GRID_ALPHA = 70
RULER_COLOR = (255, 0, 80)
FAINT_COLOR = (*RULER_COLOR, GRID_ALPHA)
RULER_MARK_LENGTH_IN_POINTS = 10
RULER_LINE_WIDTH_IN_PIXELS = 2
GRID_LINE_WIDTH_IN_PIXELS = 1
TOP_LABEL_X_OFFSET_IN_POINTS = 3
TOP_LABEL_Y_IN_POINTS = 1
LEFT_LABEL_X_IN_POINTS = 13
LEFT_LABEL_Y_OFFSET_IN_POINTS = 6
RULER_GEOMETRY_CACHE_SIZE = 8
RULER_LABEL_CACHE_SIZE = 128

# What the numbers of an enlarged part may count by: the first that leaves them this far apart.
PART_STEPS_IN_POINTS = (5, 10, 20, 50, 100)
PART_STEP_AT_LEAST_IN_PIXELS = 48

_RulerColor = tuple[int, int, int]
_RulerFill = tuple[int, int, int] | tuple[int, int, int, int]


@dataclass(frozen=True)
class _Line:
    start: tuple[int, int]
    end: tuple[int, int]
    fill: _RulerFill
    width: int


@dataclass(frozen=True)
class _Label:
    position: tuple[int, int]
    text: str
    fill: _RulerColor


@dataclass(frozen=True)
class _LabelMask:
    glyph_mask: Image.Image
    offset: tuple[int, int]


_RulerCommand = _Line | _Label


def draw_rulers(part: Image.Image) -> None:
    """Draw the ruler numbers and faint grid lines a planner reads places off.

    The lines let the planner's model place 9 clicks in 10 within 40 points of their target (off
    by 5 to 45); with rulers alone 7 in 10 (off by up to 63). Measured 17 Dec 2026, 10 clicks each.
    """
    from PIL import ImageDraw

    pen = ImageDraw.Draw(part, "RGBA")
    for command in _geometry(part.width, part.height):
        _draw_command(part, pen, command)


def draw_part_rulers(part: Image.Image, corner: tuple[int, int], scale: float) -> None:
    """Draw on an enlarged part of a picture the numbers its places have in the whole one, and a faint line at each.

    Args:
        part: The enlarged part.
        corner: Its top-left corner, in points of the whole picture.
        scale: Its pixels a point.
    """
    from PIL import ImageDraw

    step = next((each for each in PART_STEPS_IN_POINTS if each * scale >= PART_STEP_AT_LEAST_IN_PIXELS),
                PART_STEPS_IN_POINTS[-1])
    pen = ImageDraw.Draw(part, "RGBA")
    for value, across in _marks(corner[0], part.width, step, scale):
        pen.line([(across, 0), (across, part.height)], fill=FAINT_COLOR, width=GRID_LINE_WIDTH_IN_PIXELS)
        _draw_command(part, pen, _Label((across + TOP_LABEL_X_OFFSET_IN_POINTS, TOP_LABEL_Y_IN_POINTS), value, RULER_COLOR))
    pen.line([(0, 0), (part.width, 0)], fill=RULER_COLOR, width=RULER_LINE_WIDTH_IN_PIXELS)     # where the window above ends
    for value, down in _marks(corner[1], part.height, step, scale):
        if down < RULER_MARK_LENGTH_IN_POINTS:     # its number would be cut, and over the ones along the top
            continue
        pen.line([(0, down), (part.width, down)], fill=FAINT_COLOR, width=GRID_LINE_WIDTH_IN_PIXELS)
        _draw_command(part, pen, _Label((LEFT_LABEL_X_IN_POINTS, down - LEFT_LABEL_Y_OFFSET_IN_POINTS), value, RULER_COLOR))


def _marks(first: int, length: int, step: int, scale: float) -> list[tuple[str, int]]:
    """The multiples of a step along a side of an enlarged part, and the pixel of each."""
    last = first + int((length - 1) / scale)

    return [(str(value), round((value - first) * scale)) for value in range(-(-first // step) * step, last + 1, step)]


def _draw_command(part: Image.Image, pen: ImageDraw.ImageDraw, command: _RulerCommand) -> None:
    if isinstance(command, _Line):
        pen.line([command.start, command.end], fill=command.fill, width=command.width)
        return

    mask = _label_mask(command.text)
    position = (command.position[0] + mask.offset[0], command.position[1] + mask.offset[1])
    part.paste(command.fill, position, mask.glyph_mask)


@lru_cache(maxsize=RULER_LABEL_CACHE_SIZE)
def _label_mask(text: str) -> _LabelMask:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default()
    left, top, right, bottom = font.getbbox(text)
    glyph_mask = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(glyph_mask).text((-left, -top), text, fill=255, font=font)
    glyph_mask.load()
    return _LabelMask(glyph_mask, (left, top))


@lru_cache(maxsize=RULER_GEOMETRY_CACHE_SIZE)
def _geometry(width: int, height: int) -> tuple[_RulerCommand, ...]:
    commands: list[_RulerCommand] = []
    for across in range(0, width, GRID_EVERY_IN_POINTS):
        if across:
            commands.append(_Line((across, 0), (across, height), FAINT_COLOR, GRID_LINE_WIDTH_IN_PIXELS))

        commands.append(_Line((across, 0), (across, RULER_MARK_LENGTH_IN_POINTS),
                              RULER_COLOR, RULER_LINE_WIDTH_IN_PIXELS))
        commands.append(_Label((across + TOP_LABEL_X_OFFSET_IN_POINTS, TOP_LABEL_Y_IN_POINTS),
                               str(across), RULER_COLOR))

    for down in range(GRID_EVERY_IN_POINTS, height, GRID_EVERY_IN_POINTS):
        commands.append(_Line((0, down), (width, down), FAINT_COLOR, GRID_LINE_WIDTH_IN_PIXELS))
        commands.append(_Line((0, down), (RULER_MARK_LENGTH_IN_POINTS, down), RULER_COLOR,
                              RULER_LINE_WIDTH_IN_PIXELS))
        commands.append(_Label((LEFT_LABEL_X_IN_POINTS, down - LEFT_LABEL_Y_OFFSET_IN_POINTS),
                               str(down), RULER_COLOR))

    return tuple(commands)
